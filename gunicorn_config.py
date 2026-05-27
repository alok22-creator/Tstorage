import multiprocessing
import os

# Server socket
bind = "127.0.0.1:5000"
backlog = 2048

# Worker processes
# For t3.micro, we should keep it lean. 
# Gevent/Eventlet is better for streaming/IO-bound tasks like Telegram uploads.
workers = 2
worker_class = "gevent" # Requires 'gevent' package
worker_connections = 1000
timeout = 3600 # Long timeout for large file uploads
keepalive = 2

# Logging
accesslog = "-"
errorlog = "-"
loglevel = "info"

# Process naming
proc_name = "tcloud"

# Server mechanics
daemon = False
pidfile = None
umask = 0
user = None
group = None
tmp_upload_dir = None

# SSL (Usually handled by Nginx)
# keyfile = None
# certfile = None
