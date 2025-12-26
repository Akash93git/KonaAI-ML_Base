# # Copyright (C) KonaAI - All Rights Reserved
"""Module for base feature class used in feature engineering."""
import abc
import datetime
import re
import time
from typing import Callable
from typing import List
from typing import Optional

import dask.dataframe as dd
import humanize
from sklearn.base import TransformerMixin

from intelligence_base.tools.dask_tools import compute
from intelligence_base.tools.dask_tools import validate_column
from intelligence_base.utils.conf import config
from intelligence_base.utils.conf import Setup
from intelligence_base.utils.database_config import SQLDatabaseManager
from intelligence_base.utils.global_config import GlobalSettings
from intelligence_base.utils.notification import EmailNotification
from intelligence_base.utils.status import Status
from intelligence_base.utils.status import StatusType
from intelligence_base.utils.submodule import Submodule


class BaseFeature(TransformerMixin):
    """BaseFeature is an abstract base class for feature engineering in a machine learning pipeline using Dask DataFrames.
    It provides a standardized interface and validation logic for feature calculation, including index validation,
    input/output checks, and feature enablement based on database configuration.

    Notes:
        - Subclasses must implement the `calculate` method.
        - The class uses Dask for scalable data processing and expects integration with a SQL database for configuration.
        - Validation and notification mechanisms are built-in to ensure robust feature engineering workflows.
    """

    # input objects
    ddf: dd.DataFrame = None
    submodule_object: Submodule = None

    # feature metadata
    pattern_id: str = None
    module_name: str = None
    submodule_name: str = None
    description: str = None
    input_cols: List[str] = []

    # feature status
    status: StatusType = StatusType.PENDING

    # class level objects
    _global_constants = Setup().global_constants
    index: str = config.get("DATA", "INDEX")
    _db: SQLDatabaseManager = SQLDatabaseManager()
    _is_enabled: Optional[bool] = None
    _filters: Optional[List[str]] = None
    _thresholds: Optional[List[str]] = None
    _original_length: Optional[int] = None

    class Events:
        """
        A container class for event hooks used in feature calculation and validation processes.

        Attributes:
            feature_calculation_started (Optional[Callable]): Callback triggered when feature calculation starts.
            data_validation_success (Optional[Callable]): Callback triggered when data validation succeeds.
            data_validation_failure (Optional[Callable]): Callback triggered when data validation fails.
            output_validation_success (Optional[Callable]): Callback triggered when output validation succeeds.
            output_validation_failure (Optional[Callable]): Callback triggered when output validation fails.
        """

        feature_calculation_started: Optional[Callable] = None
        data_validation_success: Optional[Callable] = None
        data_validation_failure: Optional[Callable] = None
        output_validation_success: Optional[Callable] = None
        output_validation_failure: Optional[Callable] = None

    def __init__(self, submodule: Submodule) -> None:
        self.submodule_object = submodule

        self._db = GlobalSettings.instance_by_id(
            submodule.instance_id
        ).settings.projectdb

        self.events: BaseFeature.Events = self.Events()

        self.df_columns: List[str] | None = None
        self._local_dates = {}

    def _trigger_event(
        self, event_callable: Optional[Callable[["BaseFeature"], None]]
    ) -> None:
        """Checks if an event callback is set and calls it with the instance."""
        if isinstance(event_callable, Callable):
            event_callable(self)

    def validate_index(self, X: dd.DataFrame) -> bool:
        """
        Validates the presence and correctness of the index column in the data.

        Returns:
            bool: True if the index column is set, exists in the data, and the data is not empty;
                  False otherwise. Logs failure status messages for each validation step.
        """
        if not self.index:
            Status.FAILED("Index column is not set.")
            self.update_execution_status("Failed")
            return False

        if X is None or len(X.index) == 0:
            Status.FAILED("Input data is empty.")
            self.update_execution_status("Failed")
            return False

        self.index = validate_column(column_name=self.index, df=X)
        if not self.index:
            Status.FAILED(f"Index column '{self.index}' not found in data.")
            self.update_execution_status("Failed")
            return False

        return True

    @property
    def is_enabled(self) -> bool:
        """
        Checks if the feature associated with the current pattern ID is enabled.

        This method queries the database for the pattern ID using configuration constants to determine
        the relevant table and column names. If the enabled status has already been fetched, it returns
        the cached value. Otherwise, it retrieves the status from the database, caches it, and returns it.
        If the pattern ID is not found in the database, the feature is considered disabled.

        Returns:
            bool: True if the feature is enabled, False otherwise.
        """
        patterns_table = self._global_constants.get("TEST_PATTERNS", {}).get(
            "PATTERN_TABLE"
        )
        pattern_column = self._global_constants.get("TEST_PATTERNS", {}).get(
            "PATTERN_ID_COLUMN"
        )
        is_enabled_column = self._global_constants.get("TEST_PATTERNS", {}).get(
            "IS_ENABLED_COLUMN"
        )

        # if already fetched, return the value
        if self._is_enabled is not None:
            return self._is_enabled

        query = f"SELECT * FROM {patterns_table} WHERE {pattern_column} = '{self.pattern_id}'"
        # This is going to be a single row fetch
        patterns_data: Optional[dd.DataFrame] = self._db.download_table_or_query(
            query=query
        )

        # if no data found for the pattern id, disable the feature
        if patterns_data is None or len(patterns_data) == 0:
            Status.FAILED(
                f"Pattern ID '{self.pattern_id}' not found in database. Disabling the feature."
            )
            self.update_execution_status("Failed")
            self._is_enabled = False
            return self._is_enabled

        # convert to pandas dataframe
        patterns_data = patterns_data.compute()

        self._is_enabled = bool(patterns_data[is_enabled_column].values[0])
        return self._is_enabled

    def get_thresholds(self) -> List[dict]:
        """
        Fetches and structures threshold parameters for the current pattern.
        Returns a list of dicts, each representing a threshold condition.
        """
        # if not self.is_threshold:
        #     return []
        threshold_table = self._global_constants.get("THRESHOLDS", {}).get(
            "THRESHOLD_TABLE"
        )
        pattern_column = self._global_constants.get("THRESHOLDS", {}).get(
            "PATTERN_ID_COLUMN"
        )
        param_pattern = self._global_constants.get("THRESHOLDS", {}).get(
            "THRESHOLD_PARAM_PATTERN"
        )
        param_count = int(
            self._global_constants.get("THRESHOLDS", {}).get("THRESHOLD_PARAM_COUNT", 0)
        )
        param_fields = [
            f.strip()
            for f in self._global_constants.get("THRESHOLDS", {})
            .get("THRESHOLD_PARAM_FIELDS", "")
            .split(",")
        ]
        threshold_cols = [
            param_pattern.format(i=i, field=field)
            for i in range(1, param_count + 1)
            for field in param_fields
        ]
        if not threshold_cols:
            return []
        query = f"SELECT {', '.join(threshold_cols)} FROM {threshold_table} WHERE {pattern_column} = '{self.pattern_id}'"
        df = self._db.download_table_or_query(query=query)
        if df is None or len(df) == 0:
            return []
        df = df.compute()
        # Remove columns where all values are empty or null
        non_empty_cols = [
            col
            for col in df.columns
            if df[col].notnull().any() and (df[col].astype(str).str.strip() != "").any()
        ]
        df = df[non_empty_cols]

        # Group columns by param number
        self._thresholds = []
        for i in range(1, param_count + 1):
            param = {}
            for field in param_fields:
                colname = param_pattern.format(i=i, field=field)
                if colname in df.columns:
                    val = df.at[0, colname]
                    if isinstance(val, str) and val.strip() == "":
                        continue
                    param[field] = val
            # Only add if all required fields are present and not empty
            if (
                param
                and param.get("ColName")
                and param.get("Operator")
                and param.get("Value") is not None
            ):
                self._thresholds.append(param)
        return self._thresholds

    def _threshold_to_query(self, th: dict) -> str:
        """
        Converts a threshold dict to a query string for .query().
        """
        col = th.get("ColName")
        op = th.get("Operator")
        val = th.get("Value")
        dtype = th.get("Datatype", "str")

        if hasattr(self, "df_columns"):
            for df_col in self.df_columns:
                if df_col.lower() == str(col).lower():
                    col = df_col
                    break

        # Convert SQL operator to Pandas syntax
        sql_to_pandas_ops = {
            "=": "==",
            "!=": "!=",
            "<": "<",
            "<=": "<=",
            ">": ">",
            ">=": ">=",
        }
        op = sql_to_pandas_ops.get(op, op)

        if dtype and str(dtype).upper() in ("INT"):
            return f"{col} {op} {int(val)}"
        if dtype and str(dtype).upper() in ("FLOAT", "DOUBLE", "DECIMAL"):
            return f"{col} {op} {float(val)}"
        if dtype and str(dtype).upper() == "BOOL":
            val_str = "True" if str(val).lower() == "true" else "False"
            return f"{col} {op} {val_str}"
        # Assume string
        return f"{col} {op} '{val}'"

    def apply_thresholds(self, X: dd.DataFrame) -> dd.DataFrame:
        """
        Applies threshold conditions to the DataFrame using .query().
        """
        # Keep a reference to actual dataframe column names (for case mapping)
        self.df_columns = list(X.columns)

        thresholds = self.get_thresholds()
        if not thresholds:
            Status.INFO("No thresholds to apply.")
            return X
        query_strs = [self._threshold_to_query(th) for th in thresholds]
        combined_query = " and ".join(query_strs)
        try:
            X = X.query(combined_query, engine="python")
            Status.INFO(f"Thresholds applied successfully, DataFrame length: {len(X)}")
        except Exception as e:
            Status.FAILED(f"Failed to apply thresholds: {e}")
        return X

    def get_filters(self) -> List[str]:
        """
        Retrieves filter expressions for the current pattern from the database.

        This method dynamically constructs the list of parameter column names using the pattern and count
        specified in the configuration file. It then queries the patterns table for these columns for the
        current pattern ID and collects all non-empty filter expressions.

        Returns:
            List[str]: A list of non-empty filter expressions associated with the current pattern.
        """
        patterns_table = self._global_constants.get("TEST_PATTERNS", {}).get(
            "PATTERN_TABLE"
        )
        pattern_column = self._global_constants.get("TEST_PATTERNS", {}).get(
            "PATTERN_ID_COLUMN"
        )
        filter_cols = self._global_constants.get("TEST_PATTERNS", {}).get(
            "PARAM_COLUMNS"
        )
        count = int(
            self._global_constants.get("TEST_PATTERNS", {}).get("PARAM_COUNT", 0)
        )

        columns = [filter_cols.format(i=i) for i in range(1, count + 1)]
        query = (
            f"SELECT {', '.join(columns)} FROM {patterns_table} "
            f"WHERE {pattern_column} = '{self.pattern_id}'"
        )
        df = self._db.download_table_or_query(query=query)
        if df is None or len(df) == 0:
            return []
        df = df.compute()
        self._filters = []
        for col in columns:
            val = df.at[0, col] if col in df.columns else None
            if isinstance(val, str) and val.strip():
                self._filters.append(val.strip())
        return self._filters

    def get_col_mappings(self) -> dict[str, str]:
        """
        Fetches the mapping between display names and actual column names from the metadata table.

        This mapping is used to translate user-facing column names (aliases) to their corresponding
        database column names when applying filters or thresholds.

        Returns:
            dict: A dictionary mapping display names to actual column names.
        """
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
        mapping = dict(zip(df[display_col], df[to_col]))
        return mapping

    def _to_python_date(self, s: str) -> str:
        """
        Convert 'YYYY-MM-DD' into a Python datetime.date object stored in local_dict.
        Returns @varname to use inside query().
        """

        s = s.strip().strip("'").strip('"')  # remove quotes

        try:
            y, m, d = map(int, s.split("-"))
            pydate = datetime.date(y, m, d)
        except Exception as e:
            raise ValueError(
                f"Invalid date format: {s}, expected 'YYYY-MM-DD'. Error: {e}"
            ) from e

        varname = f"d_{y}_{m}_{d}"

        # store for Dask query()
        self._local_dates[varname] = pydate

        return f"@{varname}"

    def _sql_to_query(self, sql_expr: str, dtypes: dict = None) -> str:
        """
        Converts a SQL-like filter expression to a pandas-compatible query string.

        This method replaces display names in the filter expression with actual column names using the
        column mapping, translates SQL operators to Python equivalents, and handles LIKE/NOT LIKE
        expressions for string matching.

        Args:
            sql_expr (str): The SQL-like filter expression to convert.

        Returns:
            str: The pandas-compatible query string.
        """
        # Replace SQL operators with Python equivalents
        expr = sql_expr
        mapping = self.get_col_mappings()

        # replace display names with actual column names
        for display_name, actual_name in sorted(
            mapping.items(), key=lambda item: len(item[0]), reverse=True
        ):
            # \b ensures we match whole words only
            pattern = r"\b" + re.escape(display_name) + r"\b"
            expr = re.sub(
                pattern,
                lambda m, col=actual_name: col,
                expr,
                flags=re.IGNORECASE,
            )

        pattern = re.compile(
            r"\[?(\w+)\]?\s+(<>|!=|>=|<=|=|>|<|LIKE|NOT LIKE|BETWEEN)\s+(.*)",
            re.IGNORECASE,
        )
        match = pattern.match(expr)

        if not match:
            raise ValueError(f"Unsupported filter expression: {expr}")

        col, operator, value = (group.strip() for group in match.groups())

        operator = operator.upper()

        if operator in ("LIKE", "NOT LIKE"):
            clean_value = value.strip().strip("'\"")
            query_part = ""
            if clean_value.startswith("%") and clean_value.endswith("%"):
                query_part = f"{col}.str.contains('{clean_value[1:-1]}', na=False)"
            elif clean_value.startswith("%"):
                query_part = f"{col}.str.endswith('{clean_value[1:]}', na=False)"
            elif clean_value.endswith("%"):
                query_part = f"{col}.str.startswith('{clean_value[:-1]}', na=False)"
            else:
                query_part = f"{col} == '{clean_value}'"
            return f"~{query_part}" if operator == "NOT LIKE" else query_part
        if operator == "BETWEEN":
            # Handles: 'val1' AND 'val2' OR val1 AND val2
            parts = value.split(" AND ")
            if len(parts) != 2:
                # Fallback or error
                raise ValueError(f"Invalid BETWEEN syntax in: '{expr}'")

            val1 = parts[0].strip()
            val2 = parts[1].strip()

            # Detect date columns
            if dtypes and col in dtypes and ("date" in str(dtypes[col]).lower()):
                val1 = self._to_python_date(val1)
                val2 = self._to_python_date(val2)

            return f"({col} >= {val1} and {col} <= {val2})"
        # Handle standard comparison operators
        op_map = {
            "=": "==",
            "<>": "!=",
            "!=": "!=",
            ">": ">",
            "<": "<",
            ">=": ">=",
            "<=": "<=",
        }

        # Detect date column
        if dtypes and col in dtypes and ("date" in str(dtypes[col]).lower()):
            value = self._to_python_date(value)

        return f"{col} {op_map[operator]} {value}"

    # check if the feature has associated with the current pattern ID have any filters
    def apply_filters(self, X: dd.DataFrame) -> dd.DataFrame:
        """
        Applies a set of filters to the input Dask DataFrame.

        This method retrieves filter conditions using `get_filters()`, converts them into query strings,
        combines them with logical AND, and applies the resulting query to the DataFrame using Dask's
        `query` method. If no filters are present, the original DataFrame is returned unchanged.
        If an error occurs during filtering, the failure is logged via `Status.FAILED`.

        Args:
            X (dd.DataFrame): The input Dask DataFrame to filter.

        Returns:
            dd.DataFrame: The filtered Dask DataFrame.
        """
        # Placeholder for filter logic
        filters = self.get_filters()
        if not filters:
            Status.INFO("No filters to apply.")
            return X

        query_strs = [self._sql_to_query(f, dict(X.dtypes)) for f in filters]
        combined_query = " and ".join(query_strs)
        Status.INFO(
            f"Applying filters: {combined_query} " f"to DataFrame of length {len(X)}"
        )
        try:
            X = X.query(combined_query, engine="python", local_dict=self._local_dates)
            Status.INFO(f"Filters applied successfully, DataFrame length: {len(X)}")
        except Exception as e:
            Status.FAILED(f"Failed to apply filters: {e}")
        return X

    def validate_output(self, X: dd.DataFrame) -> bool:
        """
        Validates the output DataFrame by checking for the presence of the index column and matching row count.

        Parameters:
            X (dd.DataFrame): The output Dask DataFrame to validate.

        Returns:
            bool: True if the output DataFrame passes all validation checks, False otherwise.

        Validation steps:
            1. Checks if the specified index column exists in the DataFrame columns.
            2. Checks if the length of the output DataFrame matches the original input length.

        If any validation fails, sends a failure notification via email and returns False.
        """
        notifier = EmailNotification(instance_id=self.submodule_object.instance_id)

        # check if index column is present in output data
        if self.index not in X.columns:
            s = Status.FAILED(
                "Index column not found in output data.",
                self.submodule_object,
                index=self.index,
                pattern_id=self.pattern_id,
                pattern_description=self.description,
            )
            self.update_execution_status("Failed")
            self._send_notification(notifier, s)
            return False

        # check if output length matches input length
        if len(X) != self._original_length:
            s = Status.FAILED(
                f"Output data length '{len(X)}' does not match original data length '{self._original_length}'.",
                self.submodule_object,
                index=self.index,
                pattern_id=self.pattern_id,
                pattern_description=self.description,
            )
            self._send_notification(notifier, s)
            self.update_execution_status("Failed")
            return False

        return True

    def disable_test(self, reason: str = "") -> None:
        """
        Disables the test for the current feature by updating the corresponding pattern entry in the database,
        sets the feature as disabled, and sends a notification with the provided reason.
        Args:
            reason (str, optional): The reason for disabling the test. Defaults to an empty string.
        Side Effects:
            - Updates the pattern's enabled status in the database to disabled (0).
            - Sets the internal `_is_enabled` flag to False.
            - Sends a failure notification with details about the feature and reason.
        """
        notifier = EmailNotification(instance_id=self.submodule_object.instance_id)

        patterns_table = self._global_constants.get("TEST_PATTERNS", {}).get(
            "PATTERN_TABLE"
        )
        pattern_column = self._global_constants.get("TEST_PATTERNS", {}).get(
            "PATTERN_ID_COLUMN"
        )
        is_enabled_column = self._global_constants.get("TEST_PATTERNS", {}).get(
            "IS_ENABLED_COLUMN"
        )

        query = (
            f"UPDATE {patterns_table} SET {is_enabled_column} = 0 "
            f"WHERE {pattern_column} = '{self.pattern_id}'"
        )
        self._db.execute_query(query=query)
        self._is_enabled = False

        s = Status.FAILED(
            f"Feature '{self.__class__.__name__}' disabled for Pattern ID '{self.pattern_id}'-- Reason: {reason}",
            self.submodule_object,
            index=self.index,
            pattern_id=self.pattern_id,
        )
        self._send_notification(notifier, s)

    def _send_notification(self, notifier: EmailNotification, s: Status):
        notifier.add_content("Feature Calculation Failed", s.to_dict())
        notifier.send(f"Feature Calculation Failed for Pattern ID '{self.pattern_id}'")

    def update_execution_status(self, status_msg: str) -> None:
        """
        Updates the execution status of the feature in the database.

        This method updates the status of the feature associated with the current pattern ID
        in the database. It uses configuration constants to determine the relevant table and
        column names. The status is updated to the provided value.

        Args:
            status (StatusType): The new status to set for the feature.
        """
        patterns_table = self._global_constants.get("TEST_PATTERNS", {}).get(
            "PATTERN_TABLE"
        )
        pattern_column = self._global_constants.get("TEST_PATTERNS", {}).get(
            "PATTERN_ID_COLUMN"
        )
        status_column = self._global_constants.get("TEST_PATTERNS", {}).get(
            "STATUS_COLUMN"
        )

        query = (
            f"UPDATE {patterns_table} SET {status_column} = '{status_msg}' "
            f"WHERE {pattern_column} = '{self.pattern_id}'"
        )
        self._db.execute_query(query=query)

    @abc.abstractmethod
    def calculate(self, X: dd.DataFrame) -> dd.DataFrame:
        """Abstract method to calculate the feature."""
        pass

    # pylint: disable=too-many-return-statements
    def transform(self, X: dd.DataFrame) -> dd.DataFrame:
        """
        Transforms the input Dask DataFrame by applying feature engineering logic specific to the pattern.

        This method performs several validation steps before computing the feature:
            1. Validates that the pattern's module and submodule match the expected values.
            2. Checks if the pattern is enabled; skips transformation if disabled.
            3. Validates the presence of the required index column.
            4. Validates all input columns exist in the DataFrame.
            5. Applies any defined filters or amount thresholds (if implemented).
            6. Calculates the feature using the `calculate` method.
            7. Validates the output DataFrame.

        If any validation fails, the original DataFrame is returned and the appropriate status is set.

        Args:
            X (dd.DataFrame): The input Dask DataFrame to transform.

        Returns:
            dd.DataFrame: The transformed Dask DataFrame with the new feature(s) added, or the original DataFrame if validation fails.
        """
        start_time = time.perf_counter()

        self._original_length = len(X.index)

        feature_name = self.__class__.__name__

        # validate the pattern for module and submodule
        if (
            self.submodule_object.module != self.module_name
            or self.submodule_object.submodule != self.submodule_name
        ):
            Status.NOT_IMPLEMENTED(
                f"Pattern ID '{self.pattern_id}' is not valid for module '{self.submodule_object.module}' and submodule '{self.submodule_object.submodule}'."
            )
            return None

        # check if the pattern is enabled
        if not self.is_enabled:
            Status.WARNING(
                f"Pattern ID '{self.pattern_id}' is disabled. Skipping feature '{feature_name}'."
            )
            return None

        self._trigger_event(self.events.feature_calculation_started)

        # validate index column
        if not self.validate_index(X):
            self._trigger_event(self.events.data_validation_failure)
            return None

        # validate input columns
        validated_input_cols: List[str] = []
        missing_cols: List[str] = []
        for col in self.input_cols:
            validated_col = validate_column(column_name=col, df=X)
            if not validated_col:
                missing_cols.append(col)
            else:
                validated_input_cols.append(validated_col)
        self.input_cols = validated_input_cols

        if missing_cols:
            self._trigger_event(self.events.data_validation_failure)
            reason = f"Required Input columns {missing_cols} not found in data for feature '{feature_name}'."
            self.disable_test(reason=reason)
            self.status = StatusType.FAILED
            self.update_execution_status("Failed")

            raise ValueError(f"Required input columns not found :{missing_cols}")

        ddf: dd.DataFrame = X.copy()

        # apply filters if any
        ddf = self.apply_filters(ddf)
        # apply amount threshold if any
        ddf = self.apply_thresholds(ddf)

        # Ensure index column is set as dataframe index
        if self.index != ddf.index.name:
            ddf = ddf.set_index(self.index, drop=False)
        Status.INFO(
            f"Index column '{self.index}' set successfully for feature '{feature_name}'."
        )

        if ddf is not None and len(ddf) > 0:
            self._trigger_event(self.events.data_validation_success)
        else:
            self._trigger_event(self.events.data_validation_failure)
            Status.WARNING(
                f"No data available after applying filters & thresholds for feature '{feature_name}'."
            )
            self.status = StatusType.FAILED
            return None

        # Filter data for the input columns
        ddf = compute(ddf[self.input_cols])
        ddf = ddf.reset_index(drop=False)
        # remove duplicates by index and keep the first one
        ddf = ddf.drop_duplicates(subset=[self.index], keep="first")

        # calculate the feature
        ddf = self.calculate(ddf)
        ddf[self.index] = ddf[self.index].astype(X[self.index].dtype)
        X = dd.merge(
            X,
            ddf,
            on=self.index,
            how="left",
            suffixes=("_x", ""),
        )
        X[self.pattern_id] = X[self.pattern_id].fillna(0)
        X = compute(X)

        # validate output
        if not self.validate_output(X):
            self._trigger_event(self.events.output_validation_failure)
            self.status = StatusType.FAILED
            return None
        self._trigger_event(self.events.output_validation_success)

        X = X.set_index(self.index, drop=False)
        # drop all the columns except output column
        X = X[[self.pattern_id]]

        execution_time = time.perf_counter() - start_time
        Status.INFO(
            f"Feature '{feature_name}' calculated successfully in {humanize.naturaldelta(execution_time)} ({execution_time:.2f} seconds)."
        )
        self.status = StatusType.SUCCESS
        return X
