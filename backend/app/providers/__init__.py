from .docker import DockerProvider
from .rabbitmq import RabbitMQProvider

# Trusted, code-reviewed providers only. No runtime code uploads.
PROVIDERS = {"docker": DockerProvider, "rabbitmq": RabbitMQProvider}
