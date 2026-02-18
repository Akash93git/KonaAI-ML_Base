# # Copyright (C) KonaAI - All Rights Reserved
"""This starts the celery app"""
import ssl
from typing import Optional

from celery import Celery
from celery.schedules import crontab

from intelligence_base.butler.celery_broker import get_broker_url
from intelligence_base.butler.celery_config import celery_config
from intelligence_base.butler.celery_config import ExchangeName
from intelligence_base.butler.celery_config import QueueName
from intelligence_base.butler.celery_result_backend import create_tables
from intelligence_base.butler.celery_result_backend import custom_schema
from intelligence_base.butler.celery_result_backend import get_backend_url
from intelligence_base.utils.global_config import GlobalSettings
from intelligence_base.utils.status import Status


def create_celery_app() -> Optional[Celery]:
    """
    Creates and configures a Celery application instance.
    """
    try:
        celery_instance = Celery(__name__)

        # create tables for result backend
        if GlobalSettings().workerdb.is_db_connected:
            if not create_tables():
                Status.FAILED(
                    "Failed to create tables for result backend. Check database connection."
                )
                return None
        else:
            Status.FAILED(
                "Master database connection failed. Check database connection."
            )
            return None

        # setup celery app
        celery_instance.conf.update(
            broker_url=get_broker_url(),
            result_backend=get_backend_url(),
            worker_hijack_root_logger=False,
        )
        celery_instance.conf.update(celery_config)
        celery_instance.conf.database_engine_options = {"echo": False}
        celery_instance.conf.database_table_schemas = {
            "task": custom_schema,
            "group": custom_schema,
        }
        celery_instance.conf.task_default_exchange = ExchangeName
        celery_instance.conf.task_default_queue = QueueName

        # ssl config
        if GlobalSettings().broker.SSL:
            celery_instance.conf.broker_use_ssl = {
                "ssl_version": ssl.PROTOCOL_TLS_CLIENT,
                "cert_reqs": ssl.CERT_NONE,
            }

        # Configure beat schedule
        celery_instance.conf.beat_schedule = {
            "Model Monitoring": {
                "task": "automl.tasks.model_monitoring",  # Use string reference instead of function
                # run every 15 days
                "schedule": crontab(minute=0, hour=0, day_of_month="*/15"),
            }
        }

        # Beat specific configuration
        celery_instance.conf.update(
            beat_max_loop_interval=60 * 5,  # in seconds
        )

        # import tasks
        celery_instance.conf.imports = [
            "automl.tasks",
        ]
        celery_instance.autodiscover_tasks(packages=["automl"])

        return celery_instance

    except BaseException as e:
        Status.FAILED(
            "Error setting up celery. Check global configuration.", error=str(e)
        )
        return None


# Create the celery instance
celery = create_celery_app() or Celery(__name__)
# celery = create_celery_app()
# if celery is None:
#     Status.FAILED("Celery initialization failed — stopping worker")
#     raise RuntimeError("Celery initialization failed — stopping worker")
