config = {
    "settings": {
        "settings_file": "settings.json",
        "custom_features_file": "custom_features.json",
        "creds_file": "creds.yaml",
        "logs_folder": "konaai_logs",
        "instance_settings_file": "instance_settings.json",
        "global_settings_file": "global_settings.json",
        "common_columns_file": "common_columns.json",
    },
    "SPT_MASTER": {
        "instance_query": "SELECT a.ClientId, a.ClientName, a.RowId AS clientuid, a.ClientIdentifier, b.ProjectName, b.RowId AS projectuid, c.RowId AS moduleuid, c.ModuleName FROM Spectrum.ClientInfo a LEFT JOIN Spectrum.ProjectInfo b ON a.ClientId = b.ClientId LEFT JOIN MetaData.Module c ON b.ClientId = c.ClientId AND b.RiskId = c.RiskId WHERE a.IsActive = 1 AND b.IsActive = 1 AND c.IsActive = 1"
    }
}