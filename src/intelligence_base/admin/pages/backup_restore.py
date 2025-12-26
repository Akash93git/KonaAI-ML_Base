# # Copyright (C) KonaAI - All Rights Reserved
"""This module contains the backup and restore app"""
import os
import zipfile
from contextlib import contextmanager
from datetime import datetime

from nicegui import run
from nicegui import ui
from nicegui.events import UploadEventArguments

from intelligence_base.admin import theme
from intelligence_base.admin.components.spinners import create_loader
from intelligence_base.utils.conf import Setup
from intelligence_base.utils.file_mgmt import FileHandler
from intelligence_base.utils.status import Status


@contextmanager
def disable(button: ui.button):
    """Temporarily disable a UI button during an operation."""
    button.disable()
    try:
        yield
    finally:
        button.enable()


def backup_restore():
    """Render the Backup and Restore UI page."""
    with theme.frame("Backup and Restore"):
        ui.markdown("# Backup and Restore")

        with ui.column().classes("w-full"):
            with ui.column().classes("w-full gap-2"):
                download_btn = ui.button("Backup Download")
                backup_label = ui.label("").style("color: green")

                download_btn.on(
                    "click",
                    lambda: backup_and_download(backup_label, download_btn),
                )

            with ui.column().classes("w-full gap-2"):
                ui.upload(
                    label="Restore backup",
                    on_upload=lambda e: restore_from_file(e, restore_label),
                    auto_upload=True,
                    max_files=1,
                    max_total_size=5 * 1024 * 1024 * 1024,  # 5GB
                ).classes("w-full")

                restore_label = ui.label("").style("color: green")


async def backup_and_download(label: ui.element, button: ui.button) -> None:
    """Backup the database and download it as a ZIP file."""
    with disable(button):
        loader = create_loader()
        label.text = ""
        try:
            ui.notify("Backing up data", type="info")

            source_path = Setup().db_path
            if not os.path.exists(source_path) or not os.listdir(source_path):
                ui.notify("No data to backup", type="warning")
                return

            _, target_path = FileHandler().get_new_file_name(file_extension="zip")

            def zip_folder():
                with zipfile.ZipFile(target_path, "w", zipfile.ZIP_DEFLATED) as zipf:
                    for root, _, files in os.walk(source_path):
                        for file in files:
                            file_path = os.path.join(root, file)
                            zipf.write(
                                file_path,
                                os.path.relpath(file_path, source_path),
                            )

            await run.io_bound(zip_folder)

            today = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            download_filename = f"backup_{today}.zip"

            # ✅ CORRECT for your NiceGUI version
            ui.download(target_path, download_filename)

            label.text = "Backup complete. Check downloads."
            label.style("color: green")

        except BaseException as _e:
            Status.FAILED("Error backing up data", error=_e)
            ui.notify("Something went wrong. Contact support.", type="negative")
        finally:
            loader.delete()


async def restore_from_file(
    uploaded_file: UploadEventArguments, label: ui.element
) -> None:
    """Restore the database from an uploaded backup ZIP file."""
    loader = create_loader()
    label.text = ""
    try:
        if not uploaded_file.file:
            ui.notify("No file uploaded", type="warning")
            return

        _, source_path = FileHandler().get_new_file_name(file_extension="zip")
        file_content = await uploaded_file.file.read()

        def save_uploaded():
            with open(source_path, "wb") as file:
                file.write(file_content)

        await run.io_bound(save_uploaded)

        target_path = Setup().db_path
        os.makedirs(target_path, exist_ok=True)

        def extract_zip():
            with zipfile.ZipFile(source_path, "r") as zip_ref:
                zip_ref.extractall(target_path)

        await run.io_bound(extract_zip)

        ui.notify("Backup restored successfully", type="positive")
        label.text = "File uploaded successfully."
        label.style("color: green")

    except BaseException as _e:
        Status.FAILED("Error restoring backup", error=_e)
        ui.notify("Something went wrong. Contact support.", type="negative")
    finally:
        loader.delete()
