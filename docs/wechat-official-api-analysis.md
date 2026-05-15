# WeChat Official Account API Analysis

Last checked: 2026-05-13

The legacy offiaccount documentation URLs now redirect to the new WeChat service-account documentation. The implementation in this project uses the official HTTPS APIs only, without Selenium, cookies, or any platform-rule bypass.

## Official Sources

- Get access_token: https://developers.weixin.qq.com/doc/service/api/base/api_getaccesstoken.html
- Get stable access_token: https://developers.weixin.qq.com/doc/service/api/base/api_getstableaccesstoken.html
- Add permanent material: https://developers.weixin.qq.com/doc/service/api/material/permanent/api_addmaterial.html
- Add draft: https://developers.weixin.qq.com/doc/service/api/draftbox/draftmanage/api_draft_add.html
- Submit publish: https://developers.weixin.qq.com/doc/service/api/public/api_freepublish_submit.html
- Get publish status: https://developers.weixin.qq.com/doc/service/api/public/api_freepublish_get.html
- Common error codes: https://developers.weixin.qq.com/doc/oplatform/developers/errCode/

## 1. Get access_token

Endpoint:

```text
GET https://api.weixin.qq.com/cgi-bin/token?appid=APPID&secret=APPSECRET&grant_type=client_credential
```

Query parameters:

| Name | Required | Description |
| --- | --- | --- |
| appid | yes | Official account AppID. |
| secret | yes | Official account AppSecret. Must never be logged. |
| grant_type | yes | Fixed value: `client_credential`. |

Request body: none.

Success response:

```json
{
  "access_token": "ACCESS_TOKEN",
  "expires_in": 7200
}
```

Main error codes:

| Code | Meaning |
| --- | --- |
| -1 | System busy. Retry later. |
| 40001 | Invalid credential or AppSecret error. |
| 40002 | Invalid `grant_type`. |
| 40013 | Invalid AppID. |
| 40125 | Invalid AppSecret. |
| 40164 | Caller IP is not in the official account IP allowlist. |
| 40243 | AppSecret is frozen. |
| 41004 | Missing AppSecret. |
| 50004 | Token API is forbidden. |
| 50007 | Account is frozen. |

Notes and limits:

- The token is globally valid for the account and currently expires within 7200 seconds.
- AppSecret must be stored and transmitted as a secret. It must not appear in logs, API responses, or exception traces.
- WeChat recommends using the stable access_token API for server-side integrations.
- This project caches token values locally and expires them 5 minutes earlier than the WeChat response.

## 2. Get Stable access_token

Endpoint:

```text
POST https://api.weixin.qq.com/cgi-bin/stable_token
```

Request body:

| Name | Required | Description |
| --- | --- | --- |
| grant_type | yes | Fixed value: `client_credential`. |
| appid | yes | Official account AppID. |
| secret | yes | Official account AppSecret. Must never be logged. |
| force_refresh | no | Defaults to `false`. `true` forces a new token and invalidates the previous token. |

Success response:

```json
{
  "access_token": "ACCESS_TOKEN",
  "expires_in": 7200
}
```

Main error codes:

| Code | Meaning |
| --- | --- |
| -1 | System busy. Retry later. |
| 0 | OK. |
| 40002 | Invalid `grant_type`. |
| 40013 | Invalid AppID. |
| 40125 | Invalid AppSecret. |
| 40164 | Caller IP is not in the IP allowlist. |
| 41002 | Missing AppID. |
| 41004 | Missing AppSecret. |
| 43002 | POST is required. |
| 45009 | Daily quota exceeded. |
| 45011 | Minute quota exceeded. Retry more slowly. |
| 89503 | Admin confirmation required. |
| 89506 | IP request rejected by administrator. Retry after 24 hours. |
| 89507 | IP request rejected by administrator. Retry after 1 hour. |

Notes and limits:

- Stable tokens are isolated from tokens returned by the legacy `cgi-bin/token` endpoint.
- Official limits: 10,000 calls per minute and 500,000 calls per day.
- `force_refresh=true` is limited to 20 times per day and must be at least 30 seconds apart.
- Store at least 512 characters for `access_token`.
- In normal mode, repeated calls while a token is valid return the current token and remaining TTL. WeChat refreshes 5 minutes early; this project also refreshes locally 5 minutes early.

Implementation decision:

- `WechatClient.get_access_token()` uses this stable endpoint by default.
- `force_refresh` is not used by automated publishing.

## 3. Add Permanent Material

Endpoint:

```text
POST https://api.weixin.qq.com/cgi-bin/material/add_material?access_token=ACCESS_TOKEN&type=image
```

Query parameters:

| Name | Required | Description |
| --- | --- | --- |
| access_token | yes | Interface token or authorizer token. Must never be logged. |
| type | yes | `image`, `voice`, `video`, or `thumb`. Cover images use `image`. |

Multipart form body:

| Name | Required | Description |
| --- | --- | --- |
| media | yes | Media file. |
| description | only for video | JSON object with video title/introduction. |

Success response:

```json
{
  "media_id": "MEDIA_ID",
  "url": "https://..."
}
```

For images, WeChat returns both `media_id` and `url`. Draft cover images must use the permanent `media_id`.

Main error codes:

| Code | Meaning |
| --- | --- |
| 40007 | Invalid media ID. |

Notes and limits:

- Permanent image material: max 10 MB, formats `bmp`, `png`, `jpeg`, `jpg`, `gif`.
- Permanent voice material: max 2 MB, max 60 seconds, formats `mp3`, `wma`, `wav`, `amr`.
- Permanent video material: max 10 MB, MP4.
- Permanent thumb material: max 64 KB, JPG.
- Material library limits: article materials and image materials up to 100,000 each; other material types up to 1,000.
- Image URLs returned by this API are intended for Tencent-family domains. Usage outside those domains may be blocked.
- Article body image URLs from external domains are filtered by WeChat. Body images should use the dedicated article-image upload API, not arbitrary external URLs.

Implementation decision:

- This project uploads `cover_path` as permanent `image` material and stores the returned `thumb_media_id`.

## 4. Add Draft

Endpoint:

```text
POST https://api.weixin.qq.com/cgi-bin/draft/add?access_token=ACCESS_TOKEN
```

Request body:

```json
{
  "articles": [
    {
      "article_type": "news",
      "title": "TITLE",
      "author": "AUTHOR",
      "digest": "DIGEST",
      "content": "HTML_CONTENT",
      "content_source_url": "https://example.com/source",
      "thumb_media_id": "PERMANENT_IMAGE_MEDIA_ID",
      "need_open_comment": 0,
      "only_fans_can_comment": 0
    }
  ]
}
```

Important fields for normal article drafts:

| Name | Required | Description |
| --- | --- | --- |
| articles | yes | Array of article objects. |
| article_type | no | `news` or `newspic`; default is `news`. This project uses `news`. |
| title | yes | Title, total length up to 32 characters in the current official docs. |
| author | no | Author, total length up to 16 characters. |
| digest | no | Digest, total length up to 128 characters. If omitted, WeChat may use the first part of the body. |
| content | yes | Article body. Supports HTML. WeChat removes JS and filters external image URLs. Must be under official character/size limits. |
| content_source_url | no | Original article URL for "Read original". Max 1 KB. |
| thumb_media_id | required for `news` | Permanent media ID of the cover image. |
| need_open_comment | no | `0` disabled, `1` enabled. |
| only_fans_can_comment | no | `0` everyone can comment, `1` fans only. |
| pic_crop_235_1 | no | Cover crop coordinates for 2.35:1. |
| pic_crop_1_1 | no | Cover crop coordinates for 1:1. |

Success response:

```json
{
  "media_id": "MEDIA_ID"
}
```

Main error codes:

| Code | Meaning |
| --- | --- |
| 53404 | Account has been restricted from commerce/link-product ability. |
| 53405 | Inserted product information is invalid. |
| 53406 | Commerce/link-product ability is not enabled. |

Notes and limits:

- `thumb_media_id` must be a permanent media ID for normal graphic articles.
- WeChat performs content checks when creating and publishing drafts.
- The official docs currently state HTML is supported, JS is removed, external image URLs are filtered, and body size/character limits apply. Treat publish validation failures as authoritative.
- The current service-account draft API docs do not list `show_cover_pic`; this project stores it locally for compatibility but does not send it to the new `draft/add` request.

## 5. Submit Publish

Endpoint:

```text
POST https://api.weixin.qq.com/cgi-bin/freepublish/submit?access_token=ACCESS_TOKEN
```

Request body:

```json
{
  "media_id": "DRAFT_MEDIA_ID"
}
```

Success response:

```json
{
  "errcode": 0,
  "errmsg": "ok",
  "publish_id": "100000001"
}
```

Main error codes:

| Code | Meaning |
| --- | --- |
| 0 | OK. |
| 48001 | API unauthorized. Check account permissions. |
| 53503 | Draft did not pass publish checks. |
| 53504 | Draft must be used on the official WeChat admin site. |
| 53505 | Save manually on the official WeChat admin site before publishing. |

Notes and limits:

- Submit success only means the publish task was accepted. It does not mean the article is published.
- A later status query or WeChat push event is required to know the final result.
- The publish capability docs note that from July 2025, personal-subject accounts, uncertified enterprise accounts, and accounts that do not support certification lose the publish API permission.
- The API applies to service accounts; public-account availability may be limited to certified accounts.

Implementation decision:

- After successful submit, this project stores `publish_id`, moves the article to `PUBLISH_SUBMITTED`, and later calls status query.

## 6. Get Publish Status

Endpoint:

```text
POST https://api.weixin.qq.com/cgi-bin/freepublish/get?access_token=ACCESS_TOKEN
```

Request body:

```json
{
  "publish_id": "100000001"
}
```

Success response examples:

```json
{
  "publish_id": "100000001",
  "publish_status": 0,
  "article_id": "ARTICLE_ID",
  "article_detail": {
    "count": 1,
    "item": [
      {
        "idx": 1,
        "article_url": "ARTICLE_URL"
      }
    ]
  },
  "fail_idx": []
}
```

Response fields:

| Name | Description |
| --- | --- |
| publish_id | Publish task ID. |
| publish_status | Task status. |
| article_id | Returned only when publish succeeds. |
| article_detail.count | Article count on success. |
| article_detail.item[].idx | Article sequence number. |
| article_detail.item[].article_url | Permanent article URL. |
| fail_idx | Failed article indexes for some failure states. |

`publish_status` mapping:

| Status | Meaning | Project state |
| --- | --- | --- |
| 0 | Success | `PUBLISHED` |
| 1 | Publishing | Keep `PUBLISH_SUBMITTED` |
| 2 | Originality review failed | `FAILED` |
| 3 | General failure | `FAILED` |
| 4 | Platform review rejected | `FAILED` |
| 5 | All articles deleted by user after success | `FAILED` with reason |
| 6 | All articles blocked by system after success | `FAILED` with reason |

Main error codes:

| Code | Meaning |
| --- | --- |
| 40001 | Invalid credential. |
| 40002 | Invalid argument. |
| 48001 | API unauthorized. |

Notes:

- This query must be polled after `freepublish/submit`.
- WeChat may also push a `PUBLISHJOBFINISH` event to the configured server. This local tool implements polling; event receiving can be added later.

## Implementation Requirements Derived From The Docs

1. Never log `app_secret` or `access_token`; redact sensitive query/body fields in logs.
2. Cache `access_token` locally and refresh at least 5 minutes before expiry.
3. Upload cover images as permanent image materials before creating drafts.
4. Create drafts with permanent `thumb_media_id`.
5. Treat `freepublish/submit` success as "submitted", not "published".
6. Poll `freepublish/get` until a terminal status is reached.
7. Prevent repeated publish submission for the same local article by checking status and existing `publish_id`.
8. Store every external API action in `publish_logs`, with redacted summaries.
9. Surface WeChat `errcode`/`errmsg` to the local article failure fields.
10. Keep implementation limited to official WeChat APIs.
