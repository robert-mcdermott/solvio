# Solvio

Use uv for all Python work, including running scripts and managing packages.

Implement original code. Keep the project and paper consulted for initial background out of commit messages, pull requests and release notes.

On the developer laptop, keep SOLVIO_CLOUD_ONLY=1 and use cloud models exclusively. Never load local weights during development or testing on that machine. A localhost Ollama gateway is allowed for verified cloud models. Preserve local-model support for deployments on suitably provisioned servers.
