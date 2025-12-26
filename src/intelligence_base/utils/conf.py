# # Copyright (C) KonaAI - All Rights Reserved
"""This module provides all settings"""
import base64
import configparser
import json
import os
import pathlib
import secrets
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import Dict
from typing import Union

from cryptography.fernet import Fernet
from platformdirs import PlatformDirs

from intelligence_base.utils.status import Status


# ---------------------------------------------------------
# Config loading
# ---------------------------------------------------------

config_file_path = os.path.join(os.path.dirname(__file__), "config.ini")
config = configparser.ConfigParser()
config.optionxform = str
config.read(config_file_path, encoding="utf-8")

ENVIRONMENT_VAR_NAME = "INTELLIGENCE_PATH"


# ---------------------------------------------------------
# Setup class
# ---------------------------------------------------------


@dataclass
class Setup:
    """
    Setup

    Handles directory paths, environment variables,
    encryption utilities, and packaged assets.
    """

    db_path: str = None
    log_path: str = None
    temp_path: str = None

    def __init__(
        self,
        db_folder=config.get("ASSETS", "DB_FOLDER"),
        log_folder=config.get("ASSETS", "LOG_FOLDER"),
        temp_folder=config.get("ASSETS", "TEMP_FOLDER"),
    ) -> None:
        """Constructor"""

        # -------------------------------------------------
        # Resolve environment base path
        # -------------------------------------------------
        env_var = os.getenv(ENVIRONMENT_VAR_NAME) or os.getenv(
            ENVIRONMENT_VAR_NAME.lower()
        )
        env_var = (env_var or "").replace('"', "").replace("'", "").strip()

        if not env_var:
            Status.FAILED(f"Environment variable {ENVIRONMENT_VAR_NAME} is not set.")
            return

        # -------------------------------------------------
        # Runtime directories (writable)
        # -------------------------------------------------
        self.db_path = os.path.join(env_var, db_folder)
        self.log_path = os.path.join(env_var, log_folder)
        self.temp_path = os.path.join(env_var, temp_folder)

        # Set Dask temp directory
        os.environ["DASK_TEMPORARY_DIRECTORY"] = self.temp_path

        # Ensure directories exist
        self._create_directory(self.db_path)
        self._create_directory(self.log_path)
        self._create_directory(self.temp_path)

    # -----------------------------------------------------
    # Packaged assets (READ-ONLY, package-aware)
    # -----------------------------------------------------

    @property
    def assets_path(self) -> Path:
        """
        Returns the path to packaged assets.

        Works for:
        - editable installs
        - wheels
        - Docker / Kubernetes
        - PyInstaller
        """
        return resources.files("intelligence_base.assets")

    # -----------------------------------------------------
    # Helpers
    # -----------------------------------------------------

    def _create_directory(self, folder: str) -> None:
        """Create directory if it does not exist."""
        folder = folder.replace('"', "").replace("'", "").strip()
        if not os.path.exists(folder):
            os.makedirs(folder, exist_ok=True)
            try:
                os.chmod(folder, 0o770)  # nosec
            except Exception as _e:
                Status.FAILED(
                    "Unable to set permissions on folder",
                    folder=folder,
                    error=str(_e),
                )

    @property
    def global_constants(self) -> Dict:
        """Return global configuration as dict."""
        try:
            config_dict = {}
            for section in config.sections():
                config_dict[section] = {
                    option: config.get(section, option)
                    for option in config.options(section)
                }
            return config_dict
        except Exception as _e:
            Status.FAILED("Error while loading global config", error=str(_e))
            return {}

    # -----------------------------------------------------
    # Encryption helpers
    # -----------------------------------------------------

    def _encryption_key(self) -> bytes:
        encryption_key_file = os.path.join(
            self.db_path,
            config.get("SETTINGS_ENCRYPTION", "FILE_NAME"),
        )

        if os.path.exists(encryption_key_file):
            with open(encryption_key_file, "rb") as _f:
                return _f.read()

        key = base64.urlsafe_b64encode(secrets.token_bytes(32))
        with open(encryption_key_file, "wb") as _f:
            _f.write(key)
        return key

    def encrypt(self, data: Union[str, Dict]) -> str:
        """Encrypt data using Fernet."""
        if isinstance(data, Dict):
            data = json.dumps(data)

        fernet = Fernet(self._encryption_key())
        return fernet.encrypt(data.encode("utf-8")).decode("utf-8")

    def decrypt(self, data: str) -> str:
        """Decrypt data using Fernet."""
        try:
            fernet = Fernet(self._encryption_key())
            return fernet.decrypt(data.encode()).decode("utf-8")
        except Exception as _e:
            Status.FAILED("Error while decrypting settings", error=str(_e))
            return ""

    # -----------------------------------------------------
    # User data directory
    # -----------------------------------------------------

    @staticmethod
    def user_data_dir() -> pathlib.Path:
        """Return user data directory."""
        dirs = PlatformDirs("KonaAIML")
        user_data_dir = pathlib.Path(dirs.user_data_dir).resolve()
        user_data_dir.mkdir(parents=True, exist_ok=True)
        return user_data_dir
