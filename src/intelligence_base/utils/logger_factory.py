# # Copyright (C) KonaAI - All Rights Reserved
"""This module contains the LoggerFactory class to create service-specific loggers."""


from intelligence_base.utils.custom_logger import CustomLogger

class LoggerFactory:
    """Factory to create service-specific loggers"""

    _loggers = {}

    @classmethod
    def get_logger(cls, service_name: str) -> CustomLogger:
        """
        Returns a singleton logger per service.
        """
        if service_name not in cls._loggers:
            cls._loggers[service_name] = CustomLogger(
                log_name=service_name
            )
        return cls._loggers[service_name]
