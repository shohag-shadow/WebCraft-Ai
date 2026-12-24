import logging
import unittest

from celery.app.log import Logging

from services.celery import celery_app


class CeleryLoggingTests(unittest.TestCase):
    def test_celery_startup_keeps_the_shared_root_handler(self):
        root = logging.getLogger()
        original_handlers = list(root.handlers)
        original_setup = Logging._setup
        task_logger = logging.getLogger("celery.task")
        original_task_propagate = task_logger.propagate

        try:
            Logging._setup = False
            celery_app.log.setup_logging_subsystem(loglevel=logging.INFO)

            self.assertEqual(root.handlers, original_handlers)
            self.assertTrue(task_logger.propagate)
        finally:
            root.handlers = original_handlers
            task_logger.propagate = original_task_propagate
            Logging._setup = original_setup


if __name__ == "__main__":
    unittest.main()
