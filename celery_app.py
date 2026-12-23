import os

from celery import Celery


celery_app = Celery(
    "image_preprocessing",
    broker=os.getenv("CELERY_BROKER_URL", "redis://redis:6379/0"),
    backend=os.getenv("CELERY_RESULT_BACKEND", "redis://redis:6379/0"),
)
celery_app.conf.update(
    task_track_started=True,
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
)


###MONGODB_URI=mongodb+srv://sathvik_db_user:XA3wO3ooEs9Xpkc2@zuget-stg.tiwipib.mongodb.net/?appName=zuget-stg
#MONGODB_DATABASE=ecomm
#MONGODB_ITEMS_COLLECTION=items
#MONGODB_VTON_COLLECTION=vton_item
#MONGODB_FAILED_COLLECTION=vton_item_failed
#MONGODB_DRY_RUN=false

#QWEN_API_URL=http://192.168.0.56:8888/v1/chat/completions
#QWEN_MODEL=qwen3.5-4b
#SCHEDULE_INTERVAL_MINUTES=60
#SCHEDULED_CSV_PATH=
#MONGO_SCHEDULER_LIMIT=500

#CELERY_BROKER_URL=redis://localhost:6379/0
#CELERY_RESULT_BACKEND=redis://localhost:6379/0