# # Copyright (C) KonaAI - All Rights Reserved
"""This module contains the Celery broker configuration settings."""
import ast
import json
import logging
from urllib.parse import quote

import pika.spec
from pika.adapters.blocking_connection import BlockingChannel
from pika.spec import BasicProperties

from intelligence_base.butler.celery_config import QueueName
from intelligence_base.utils.global_config import GlobalSettings
from intelligence_base.utils.status import Status

# change pika logging level to ERROR
logging.getLogger("pika").setLevel(logging.ERROR)


class Message:
    """
    A class to represent a message with its properties and method frame.
    Attributes:
    ----------
    id : str
        The unique identifier of the message.
    body : dict
        The body of the message.
    properties : BasicProperties
        The properties of the message, including headers and timestamp.
    method_frame : pika.spec.Basic.GetOk
        The method frame of the message.
    Methods:
    -------
    to_dict() -> dict:
        Converts the message attributes to a dictionary format.
    """
    id: str
    body: dict
    properties: BasicProperties
    method_frame: pika.spec.Basic.GetOk

    def to_dict(self) -> dict:
        """
        Converts the task properties to a dictionary representation.

        Returns:
            dict: A dictionary containing the task details with the following keys:
                - "Task ID": The ID of the task.
                - "Task Name": The name of the task.
                - "Submission Time" (optional): The timestamp when the task was submitted.
                - "Task Args" (optional): The arguments of the task if available.
                - "Task Kwargs" (optional): The keyword arguments of the task if available.
        """
        Status.INFO("Converting message to dictionary", task_id=self.id)

        d = {
            "Task ID": self.id,
            "Task Name": self.properties.headers.get("task"),
        }

        try:
            if self.properties.timestamp:
                d["Submission Time"] = self.properties.timestamp

            args = self.properties.headers.get("argsrepr")
            if args and args != "()":
                d["Task Args"] = args

            kwargs = self.properties.headers.get("kwargsrepr")
            if kwargs and kwargs != "{}":
                d["Task Kwargs"] = ast.literal_eval(kwargs)

            Status.SUCCESS("Message converted to dict", task_id=self.id)

        except BaseException as _e:
            Status.FAILED("Message dict conversion failed", error=str(_e))

        return d


# -------------------------------------------------------

def get_pending_messages() -> list:
    """
    Fetches the list of pending messages from RabbitMQ.
    This function connects to the RabbitMQ server using the connection parameters
    specified in the global settings, retrieves the pending messages, and returns
    them as a list. If an error occurs during the process, it logs the error and
    returns an empty list.

    Returns:
        list: A list of pending messages from RabbitMQ. If an error occurs, an empty
        list is returned.
    """
    Status.INFO("Starting pending message fetch from RabbitMQ")

    connection = None
    channel = None

    try:
        Status.INFO("Loading broker credentials")
        settings = GlobalSettings().broker

        credentials = pika.PlainCredentials(
            username=settings.UserName,
            password=settings.Password.get_secret_value(),
        )

        Status.INFO(
            "Creating RabbitMQ connection",
            host=settings.HostName,
            port=settings.Port,
            vhost=settings.VirtualHost,
        )

        connection = pika.BlockingConnection(
            pika.ConnectionParameters(
                host=settings.HostName,
                port=settings.Port,
                virtual_host=settings.VirtualHost,
                credentials=credentials,
            )
        )

        Status.SUCCESS("RabbitMQ connection established")

        channel = connection.channel()
        Status.SUCCESS("RabbitMQ channel opened")

        messages = _list_pending_messages(channel)

        Status.SUCCESS(
            "Pending message fetch completed",
            message_count=len(messages),
        )

        return messages

    except BaseException as _e:
        Status.FAILED("Error while fetching pending messages", error=str(_e))

    finally:
        if channel:
            Status.INFO("Closing channel")
            channel.close()

        if connection:
            Status.INFO("Closing connection")
            connection.close()

    return []


# -------------------------------------------------------

def _list_pending_messages(channel: BlockingChannel) -> list:
    Status.INFO("Declaring queue (passive)", queue=QueueName)

    queue_state = channel.queue_declare(
        queue=QueueName,
        durable=True,
        passive=True,
    )

    message_count = queue_state.method.message_count
    Status.SUCCESS("Queue declared", message_count=message_count)

    messages = []

    for i in range(message_count):
        Status.INFO("Fetching message", index=i + 1)

        method_frame, properties, body = channel.basic_get(
            queue=QueueName,
            auto_ack=False,
        )

        mf: pika.spec.Basic.GetOk = method_frame
        prop: BasicProperties = properties

        if not mf or not prop:
            Status.NOT_FOUND("Empty message frame encountered")
            continue

        msg_task_id = prop.correlation_id

        if not msg_task_id:
            Status.NOT_FOUND("Message without correlation_id skipped")
            continue

        try:
            message = Message()
            message.id = msg_task_id
            message.body = json.loads(body)
            message.properties = prop
            message.method_frame = mf

            messages.append(message)

            Status.SUCCESS("Message loaded", task_id=msg_task_id)

        except BaseException as _e:
            Status.FAILED(
                "Message parsing failed",
                task_id=msg_task_id,
                error=str(_e),
            )

    Status.SUCCESS("All pending messages processed")
    return messages


# -------------------------------------------------------

def ack_message(task_id: str) -> bool:
    """
    Acknowledge a message in RabbitMQ with the given task ID.
    This function connects to a RabbitMQ broker, searches for a message with the specified task ID,
    and acknowledges it if found. If the message is acknowledged successfully, it returns True.
    Otherwise, it returns False.

    Args:
        task_id (str): The task ID of the message to be acknowledged.

    Returns:
        bool: True if the message with the specified task ID is acknowledged successfully, False otherwise.

    Raises:
        Exception: If there is an error while connecting to RabbitMQ or acknowledging the message.
    """
    Status.INFO("Starting message acknowledgement", task_id=task_id)

    connection = None
    channel = None
    success = False

    try:
        settings = GlobalSettings().broker

        Status.INFO("Preparing broker credentials")

        credentials = pika.PlainCredentials(
            username=settings.UserName,
            password=settings.Password.get_secret_value(),
        )

        Status.INFO("Opening RabbitMQ connection")

        connection = pika.BlockingConnection(
            pika.ConnectionParameters(
                host=settings.HostName,
                port=settings.Port,
                virtual_host=settings.VirtualHost,
                credentials=credentials,
            )
        )

        Status.SUCCESS("Connection established")

        channel = connection.channel()
        Status.SUCCESS("Channel opened")

        queue_state = channel.queue_declare(
            queue=QueueName,
            durable=True,
            passive=True,
        )

        message_count = queue_state.method.message_count
        Status.INFO("Scanning queue for task", message_count=message_count)

        for i in range(message_count):
            method_frame, properties, _ = channel.basic_get(
                queue=QueueName,
                auto_ack=False,
            )

            mf: pika.spec.Basic.GetOk = method_frame
            prop: BasicProperties = properties

            if not mf or not prop:
                continue

            msg_task_id = prop.correlation_id

            if msg_task_id == task_id:
                Status.INFO("Matching message found", task_id=task_id)

                channel.basic_ack(mf.delivery_tag)

                Status.SUCCESS(
                    "Message acknowledged",
                    task_id=task_id,
                    delivery_tag=mf.delivery_tag,
                )

                success = True
                break

        if not success:
            Status.NOT_FOUND("Task ID not found in queue", task_id=task_id)

    except BaseException as _e:
        Status.FAILED("Acknowledgement failed", task_id=task_id, error=str(_e))

    finally:
        if channel:
            Status.INFO("Closing channel")
            channel.close()

        if connection:
            Status.INFO("Closing connection")
            connection.close()

    return success


# -------------------------------------------------------

def get_broker_url() -> str:
    """
    Retrieves the broker URL from the global settings.

    Returns:
        str: The broker URL.
    """
    Status.INFO("Constructing broker URL")

    settings = GlobalSettings().broker

    uid = settings.UserName
    pwd = quote(settings.Password.get_secret_value())
    host = settings.HostName
    vhost = settings.VirtualHost
    port = settings.Port
    use_ssl = settings.SSL

    Status.INFO("Validating broker configuration")

    if not all([uid, pwd, host, vhost, port]):
        Status.FAILED("Broker config missing")
        raise ValueError("Broker details are missing")

    Status.INFO("Broker configuration validated", host=host, port=port, vhost=vhost, ssl=use_ssl)
    protocol = "amqps" if use_ssl else "amqp"

    uri = f"{protocol}://{uid}:{pwd}@{host}:{port}/{vhost}"

    Status.SUCCESS(
        "Broker URL built successfully",
        protocol=protocol,
        uid=uid,
        host=host,
        port=port,
        vhost=vhost,
    )

    return uri
