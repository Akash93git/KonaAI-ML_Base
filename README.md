# Release Notes
## 22nd December 2025
1. Created Base repository.


# Known Issues
1.	In case the dependency installation fails due to build process on windows, try installing https://visualstudio.microsoft.com/visual-cpp-build-tools/.

# RabbitMQ Setup
- Installation
https://www.onlinetutorialspoint.com/windows/how-to-install-rabbitmq-on-windows-10.html

- SSL Setup
https://help.matrix42.com/010_SUEM/010_UUX_for_Secure_UEM/090KnowledgeBase/Securing_RabbitMQ_with_TLS%2F%2FSSL

- Troubleshooting for SSL
In case you find SSL issue check for erling cookie value in following files
    - C:\Windows\System32\config\systemprofile\.erlang.cookie
    - C:\Users\<Username>\.erlang.cookie

    The value should be same in both the files.
- Also make sure that rabbitmq.conf is also present in C:\Users\<user>\AppData\Roaming\RabbitMQ
