BOT_NAME = "gesundinfo"

SPIDER_MODULES = ["gesundinfo.spiders"]
NEWSPIDER_MODULE = "gesundinfo.spiders"

# Ensure correct pipeline class name
ITEM_PIPELINES = {
    "gesundinfo.pipelines.GesundinfoPostgresPipeline": 300,
}

# Modify according to your local Postgres configuration
POSTGRES_HOST = "localhost"
POSTGRES_PORT = 5432
POSTGRES_DB = "gesundinfo"
POSTGRES_USER = "tongxinzhang"
POSTGRES_PASSWORD = ""  # leave empty if using peer/local auth

# Optional: avoid getting banned
ROBOTSTXT_OBEY = True
DOWNLOAD_DELAY = 0.5

LOG_LEVEL = "INFO"
