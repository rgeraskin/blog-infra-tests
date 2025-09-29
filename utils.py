"""Base infrastructure test utilities."""

import logging
import os
import subprocess
import sys
import time
import unittest

# Default timeout constants
DEFAULT_TIMEOUT_SECONDS = 15
DEFAULT_CHECK_INTERVAL = 5


class BaseInfraTest(unittest.TestCase):
    """
    Base test class for infrastructure tests.

    Provides common setup and utilities for Kubernetes-based tests including:
    - Automatic logging configuration
    - kubectl context and environment detection
    """

    # Class variables shared across all test instances
    no_cleanup = False
    logger = None
    current_context = None
    cluster_name = None
    env_name = None
    namespace = None

    @classmethod
    def setUpClass(cls):
        """
        Set up class-level variables once before all test methods.

        Initializes:
        - cls.no_cleanup: Boolean flag for cleanup behavior
        - cls.logger: Configured logger instance for the test class
        - cls.current_context: Current kubectl context
        - cls.cluster_name: Cluster name derived from context
        - cls.env_name: Environment name derived from context
        - cls.namespace: Test namespace in format 'infra-tests-<test_name>'
        """
        _, cls.no_cleanup = cls.configure_logging()
        cls.logger = logging.getLogger(cls.__name__)

        # Set kubectl context, cluster name, and environment name
        (
            cls.current_context,
            cls.cluster_name,
            cls.env_name,
        ) = cls.parse_cluster_context()

        # Set namespace based on test class name
        test_name = cls.__name__.lower()
        cls.namespace = f"infra-tests-{test_name}"

        # Create namespace in current context
        cls.logger.debug(
            "📦 Creating test namespace in current context: %s", cls.current_context
        )
        cls.run_command(
            f"kubectl --context {cls.current_context}"
            f" create namespace {cls.namespace}",
        )

    def setUp(self):
        """
        Common setup for all infrastructure tests.

        Sets up instance variables from class variables:
        - self.logger: Configured logger instance (from class variable)
        - self.current_context: Current kubectl context (from class variable)
        - self.cluster_name: Cluster name derived from context (from class variable)
        - self.env_name: Environment name derived from context (from class variable)
        - self.namespace: Test namespace in format 'infra-tests-<test_name>'
                         (from class variable)
        - self.no_cleanup: Boolean flag for cleanup behavior (from class variable)
        """
        # Use class variables for consistency across all test instances
        self.no_cleanup = type(self).no_cleanup or False
        self.logger = type(self).logger
        self.current_context = type(self).current_context or ""
        self.cluster_name = type(self).cluster_name or ""
        self.env_name = type(self).env_name or ""
        self.namespace = type(self).namespace or ""

        self.logger.debug("Starting test setup for %s...", type(self).__name__)

        print()  # dummy print to add newline after test description
        self.logger.info("🔧 Testing context: %s", self.current_context)
        self.logger.info("🏗️ Cluster name: %s", self.cluster_name)
        self.logger.info("🌍 Environment: %s", self.env_name)
        self.logger.info("📦 Test namespace: %s", self.namespace)

    @classmethod
    def tearDownClass(cls, context=None):
        """
        Clean up test namespace once after all tests complete.

        Args:
            context: Optional kubectl context name. If None, uses current context.

        Safety features:
        - Only deletes namespaces starting with 'infra-tests-'
        - Respects no_cleanup flag from logging configuration
        - Gracefully handles non-existent namespaces
        """
        if not cls.no_cleanup:
            # Get context - use provided context or current context
            if context is None:
                current_context = cls.current_context
            else:
                current_context = context

            # Use namespace from class variable
            namespace = cls.namespace

            # Safety check: only delete namespaces starting with 'infra-tests-'
            if not namespace.startswith("infra-tests-"):
                cls.logger.warning(
                    "⚠️ Skipping cleanup for namespace '%s' - "
                    "does not start with 'infra-tests-'",
                    namespace,
                )
                # error test to pay attention to
                raise ValueError(
                    f"Namespace does not start with 'infra-tests-': {namespace}"
                )

            # Clean up cluster
            cls.logger.info(
                "🗑️  Deleting test namespace: %s, context: %s",
                namespace,
                current_context,
            )
            cls.run_command(
                f"kubectl --context {current_context} delete "
                f"namespace {namespace} "
                "--ignore-not-found=true --timeout=60s",
                check=False,
            )

            cls.logger.debug(
                "🏁 Test cleanup finished successfully for context %s", current_context
            )
        else:
            cls.logger.debug("🔍 Skipping cleanup in DEBUG mode")

    @classmethod
    def parse_cluster_context(cls) -> tuple[str, str, str]:
        """
        Parse kubectl context and derive cluster information.

        Returns:
            tuple: (current_context, cluster_name, env_name)

        Context parsing logic:
            - Gets context from KUBECTL_CONTEXT env var or current kubectl context
        """
        current_context = os.getenv("KUBECTL_CONTEXT")
        if not current_context:
            current_context = cls.run_command("kubectl config current-context")

        # Derive cluster name from context
        cluster_name = current_context

        # Derive environment name from context
        env_name = cluster_name.removesuffix("-aws")

        return current_context, cluster_name, env_name

    @staticmethod
    def configure_logging(log_level: str | None = None) -> tuple[int, bool]:
        """
        Configure logging settings.

        Args:
            log_level (str, optional): Log level. Defaults to LOG_LEVEL or 'INFO'

        Returns:
            tuple: (level, no_cleanup) where level is logging level and
                   no_cleanup is whether cleanup should be skipped

        Side effects:
            - Configures root logger if not already configured
            - Sets sys.tracebacklimit to 0 if log level is not DEBUG
        """
        if log_level is None:
            log_level = os.getenv("LOG_LEVEL", "INFO")

        level = getattr(logging, log_level.upper(), None)
        if level is None:
            raise ValueError(f"Invalid log level: {log_level}")

        # Only configure if not already configured
        if not logging.getLogger().handlers:
            logging.basicConfig(
                level=level,
                format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
                datefmt="%Y-%m-%d %H:%M:%S",
            )

        # Don't scare the user with tracebacks if the log level is not DEBUG
        if level != logging.DEBUG:
            sys.tracebacklimit = 0

        # Don't cleanup resources if the log level is DEBUG
        no_cleanup = level == logging.DEBUG

        return level, no_cleanup

    @classmethod
    def run_command(cls, cmd: str, check=True, **kwargs):
        """
        Execute a command and return its output using the class logger.

        Args:
            cmd (str): The command to execute as a string. Will be split on spaces.
            check (bool, optional): If True, raises CalledProcessError on non-zero
                exit codes. Defaults to True.
            **kwargs: Additional keyword arguments passed to subprocess.run().

        Returns:
            str: The stdout output of the command, decoded as UTF-8 and stripped
                of leading/trailing whitespace.

        Raises:
            subprocess.CalledProcessError: If the command returns a non-zero exit
                code and check=True.
        """
        cls.logger.debug("Executing command: %s", cmd)
        cmd_list = cmd.split(" ")
        cls.logger.debug("Command list: %s", cmd_list)
        try:
            res = subprocess.run(
                cmd_list, capture_output=True, check=check, text=True, **kwargs
            )
        except subprocess.CalledProcessError as e:
            cls.logger.error("Command failed: %s", cmd)
            cls.logger.error("Command output: %s", e.stdout)
            cls.logger.error("Command error: %s", e.stderr)
            cls.logger.error("Command return code: %s", e.returncode)
            # Re-raise with original error for debugging
            if check:
                raise e

        return res.stdout.strip()

    def command(self, cmd: str, check=True, **kwargs):
        """
        Execute a command and return its output.

        Args:
            cmd (str): The command to execute as a string. Will be split on spaces.
            check (bool, optional): If True, raises CalledProcessError on non-zero
                exit codes. Defaults to True.
            **kwargs: Additional keyword arguments passed to subprocess.run().

        Returns:
            str: The stdout output of the command.
        """
        return type(self).run_command(cmd, check, **kwargs)

    def wait_for_condition(  # pylint: disable=inconsistent-return-statements
        self,
        condition_check_func,
        condition_description: str,
        timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
        check_interval: int = DEFAULT_CHECK_INTERVAL,
    ):
        """
        Wait for a condition to be met with timeout and polling.

        Args:
            condition_check_func: Function that returns True when condition is met.
                Should raise subprocess.CalledProcessError if condition not met.
            condition_description: Human-readable description of what we're waiting for
            timeout_seconds: Maximum time to wait in seconds
            check_interval: Time between checks in seconds

        Returns:
            Any: Return value from condition_check_func when successful

        Raises:
            AssertionError: If condition is not met within timeout
        """

        self.logger.debug(
            "⏳ Waiting for %s (timeout: %ds, interval: %ds)...",
            condition_description,
            timeout_seconds,
            check_interval,
        )

        start_time = time.time()

        while time.time() - start_time < timeout_seconds:
            try:
                result = condition_check_func()
                self.logger.debug("✅ %s condition met", condition_description)
                return result
            except (subprocess.CalledProcessError, AssertionError):
                pass

            elapsed = int(time.time() - start_time)
            remaining = timeout_seconds - elapsed
            self.logger.debug(
                "%s not yet ready, waiting %ds... (%ds remaining)",
                condition_description,
                check_interval,
                remaining,
            )
            time.sleep(check_interval)

        self.fail(
            f"{condition_description} condition not met after "
            f"{timeout_seconds}s timeout"
        )
