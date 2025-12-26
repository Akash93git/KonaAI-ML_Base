# # Copyright (C) KonaAI - All Rights Reserved
"""Module for base feature class used in feature engineering."""
from typing import Optional

from pydantic import BaseModel

from intelligence_base.utils.conf import Setup
from intelligence_base.utils.global_config import GlobalSettings
from intelligence_base.utils.submodule import Submodule


class ColumnMapping(BaseModel):  # Add BaseModel inheritance
    """Class for handling column name mappings."""

    submodule_object: Optional[Submodule] = None  # Define the field here

    # Initialize instance attributes in Config
    class Config:
        """Configuration attributes for the ColumnMapping class."""

        arbitrary_types_allowed = True

    def __init__(self, submodule: Optional[Submodule] = None) -> None:
        # Call parent __init__ first
        super().__init__(submodule_object=submodule)
        self._global_constants = Setup().global_constants
        self._db = GlobalSettings.instance_by_id(
            submodule.instance_id
        ).settings.projectdb

    def get_col_mappings(self) -> dict[str, str]:
        """
        Fetches the mapping between display names and actual column names from the metadata table.

        This mapping is used to translate user-facing column names (aliases) to their corresponding
        database column names when applying filters or thresholds.

        Returns:
            dict: A dictionary mapping display names to actual column names.
        """
        if not self.submodule_object:
            return {}

        metadata_table = self._global_constants.get("MAPPING", {}).get(
            "UDM_MAPPING_TABLE"
        )
        display_col = self._global_constants.get("MAPPING", {}).get(
            "DISPLAY_NAME_COLUMN"
        )
        to_col = self._global_constants.get("MAPPING", {}).get(
            "TO_COLUMN_TO_BE_REPLACED"
        )
        to_table_col = self._global_constants.get("MAPPING", {}).get("TO_TABLE")
        to_table_value = self.submodule_object.get_data_table_name()

        query = f"SELECT {display_col}, {to_col} FROM {metadata_table} where {to_table_col} = '{to_table_value}' AND ({display_col} <> '') AND ({to_col} <> '')"
        df = self._db.download_table_or_query(query=query)
        if df is None or len(df) == 0:
            return {}
        df = df.compute()

        mapping = dict(zip(df[to_col].str.lower(), df[display_col]))
        return mapping
