# # Copyright (C) KonaAI - All Rights Reserved
"""This Module handles the login page for the application."""
import bcrypt
import yaml
from nicegui import app
from nicegui import ui

from intelligence_base.admin import theme
from intelligence_base.admin.utils import config
from intelligence_base.utils.conf import Setup


# --------------------------------------------------
# Authenticate user
# --------------------------------------------------
def authenticate(user_name, password):
    """
    Authenticates a user by validating the provided username and password
    against credentials stored in a YAML file.
    """

    # ✅ CORRECT: use importlib.resources-compatible path
    yaml_path = Setup().assets_path.joinpath(config.get("settings", "CREDS_FILE"))

    with yaml_path.open(encoding="utf-8") as file:
        yml = yaml.load(file, Loader=yaml.SafeLoader)

    users = yml["credentials"]["usernames"]
    secret_key = yml["secret"]["salt"].encode("ASCII")

    if user_name in users:
        hashed_password = users[user_name]["password"].encode("ASCII")
        if hashed_password == bcrypt.hashpw(
            password.encode("ASCII"),
            secret_key,
        ):
            return True

    return False


# --------------------------------------------------
# Login UI
# --------------------------------------------------
def login():
    """Handle user login UI."""

    with theme.frame("Login"):
        ui.page_title("Login")
        ui.markdown("# KonaAI Intelligence Server")
        ui.separator()

        def on_login_click():
            username = username_input.value
            password = password_input.value

            if authenticate(username, password):

                # Save authenticated state
                app.storage.user["authenticated"] = True

                # Navigate to home
                ui.navigate.to("/", new_tab=False)

                ui.timer(
                    0.1,
                    lambda: ui.notify("Login successful!", type="positive"),
                    once=True,
                )
            else:
                ui.notify("Incorrect username or password", type="negative")

        with ui.column().classes("absolute-center items-center"):
            ui.label("Login").style("font-size: 2em; font-weight: bold;")

            username_input = (
                ui.input(label="Username", placeholder="Enter username")
                .classes("w-full border-2 rounded-md flex-grow")
                .props("outlined")
            )

            password_input = (
                ui.input(
                    label="Password",
                    password=True,
                    placeholder="Enter password",
                    password_toggle_button=True,
                )
                .classes("w-full border-2 rounded-md flex-grow")
                .props("outlined")
            )

            ui.button(
                "Login",
                on_click=on_login_click,
            ).classes(
                "mt-4"
            ).style("width: 200px;")
