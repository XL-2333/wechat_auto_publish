CREATE TABLE IF NOT EXISTS articles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title VARCHAR(128) NOT NULL,
    author VARCHAR(64),
    digest VARCHAR(512),
    content TEXT NOT NULL,
    content_format VARCHAR(32) NOT NULL DEFAULT 'html',
    cover_path VARCHAR(1024),
    thumb_media_id VARCHAR(255),
    show_cover_pic INTEGER NOT NULL DEFAULT 1,
    content_source_url VARCHAR(1024),
    need_open_comment INTEGER NOT NULL DEFAULT 0,
    only_fans_can_comment INTEGER NOT NULL DEFAULT 0,
    priority INTEGER NOT NULL DEFAULT 0,
    planned_publish_time DATETIME,
    status VARCHAR(32) NOT NULL DEFAULT 'DRAFT_LOCAL',
    media_id VARCHAR(255),
    publish_id VARCHAR(255) UNIQUE,
    article_id VARCHAR(255) UNIQUE,
    locked_at DATETIME,
    fail_reason TEXT,
    error_code INTEGER,
    error_message TEXT,
    published_at DATETIME,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS ix_articles_status ON articles(status);
CREATE INDEX IF NOT EXISTS ix_articles_priority ON articles(priority);
CREATE INDEX IF NOT EXISTS ix_articles_media_id ON articles(media_id);
CREATE INDEX IF NOT EXISTS ix_articles_publish_id ON articles(publish_id);
CREATE INDEX IF NOT EXISTS ix_articles_article_id ON articles(article_id);
CREATE INDEX IF NOT EXISTS ix_articles_published_at ON articles(published_at);

CREATE TABLE IF NOT EXISTS publish_config (
    id INTEGER PRIMARY KEY,
    app_id VARCHAR(128),
    app_secret VARCHAR(255),
    auto_publish_enabled INTEGER NOT NULL DEFAULT 0,
    publish_time VARCHAR(5) NOT NULL DEFAULT '09:00',
    daily_publish_limit INTEGER NOT NULL DEFAULT 1,
    selection_strategy VARCHAR(32) NOT NULL DEFAULT 'priority',
    random_delay_minutes INTEGER NOT NULL DEFAULT 0,
    continue_on_failure INTEGER NOT NULL DEFAULT 1,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS publish_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    article_id INTEGER,
    action VARCHAR(64) NOT NULL,
    request_summary TEXT,
    response_summary TEXT,
    success INTEGER NOT NULL DEFAULT 0,
    error_code INTEGER,
    error_message TEXT,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(article_id) REFERENCES articles(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS ix_publish_logs_article_id ON publish_logs(article_id);
CREATE INDEX IF NOT EXISTS ix_publish_logs_action ON publish_logs(action);
CREATE INDEX IF NOT EXISTS ix_publish_logs_created_at ON publish_logs(created_at);
