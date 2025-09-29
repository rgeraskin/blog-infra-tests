"""Tests for Cluster Autoscaler functionality."""

import json
import os
import time
import unittest

from utils import BaseInfraTest


class ClusterAutoscaler(BaseInfraTest):
    """
    Test suite for Cluster Autoscaler functionality.

    This test suite validates the proper functioning of cluster autoscaler by:
    1. Creating a deployment that requires more nodes than currently available
    2. Ensuring pods are scheduled with proper affinity rules
    3. Verifying that cluster autoscaler scales up the node group
    4. Confirming all pods are eventually scheduled

    Prerequisites:
        - kubectl configured with proper context access
        - Cluster autoscaler installed and configured in the target cluster
        - Target node group configured for autoscaling
        - Proper node labels configured (eks.amazonaws.com/nodegroup or nodegroup)

    Test Environment Setup:
        - Uses current kubectl context or KUBECTL_CONTEXT environment variable
        - Creates temporary deployment with name 'infra-tests-cluster-autoscaler'
        - Automatically cleans up resources after each test

         Node Group Detection:
         - EKS: Uses label 'eks.amazonaws.com/nodegroup' with pattern
           '<cluster>_<nodegroup>_<version><digits>'

    Expected Node Group Names:
        - EKS clusters: 'main'
    """

    RESOURCE_NAME = "infra-tests-cluster-autoscaler"
    TIMEOUT_SECONDS = 300  # 5 minutes
    DEPLOYMENT_CHECK_DELAY_SECONDS = 5

    def setUp(self):
        """Set up test environment and cluster-autoscaler specific configuration."""
        super().setUp()

        # Explicitly set file path for this test
        self.deployment_path = os.path.join(
            os.path.dirname(__file__), "deployment.yaml"
        )

        # Detect cluster type and configure node group parameters
        self.nodegroup_label_key = "eks.amazonaws.com/nodegroup"
        self.nodegroup_name = "main"

        self.logger.debug("📁 Test files - Deployment: %s", self.deployment_path)
        self.logger.debug(
            "⏱️ Timeout: %ds, Deployment check delay: %ds",
            self.TIMEOUT_SECONDS,
            self.DEPLOYMENT_CHECK_DELAY_SECONDS,
        )

    def _get_target_nodes(self):
        """
        Get nodes in the target node group using a single kubectl command.

        Returns:
            list: List of node names in the target node group

        Raises:
            AssertionError: If no nodes are found in the target node group
        """
        # EKS: Get all nodes and filter for target nodegroup
        nodes_cmd = f"kubectl --context {self.current_context} get nodes -o json"
        output = self.command(nodes_cmd)
        nodes_data = json.loads(output)

        # Filter nodes containing the target nodegroup
        target_nodes = []
        for node in nodes_data.get("items", []):
            node_name = node["metadata"]["name"]
            labels = node["metadata"].get("labels", {})
            label_value = labels.get("eks.amazonaws.com/nodegroup", "")

            if label_value and self.nodegroup_name in label_value:
                target_nodes.append(node_name)
                nodegroup_label_value = label_value

        self.assertGreater(
            len(target_nodes),
            0,
            f"No nodes found for node group {self.nodegroup_name}",
        )
        return target_nodes, nodegroup_label_value

    def test_cluster_autoscaler(self):
        """
        Test that cluster autoscaler properly scales up nodes when needed.

        This test validates the cluster autoscaler's ability to:
        1. Detect when pods cannot be scheduled due to resource constraints
        2. Scale up the target node group to accommodate pending pods
        3. Ensure all pods are eventually scheduled on nodes in the target group

        Test Flow:
        1. Count current nodes in the target node group
        2. Create a deployment with (node_count + extra_replicas) replicas
        3. Configure pod anti-affinity to spread pods across different nodes
        4. Configure node affinity to ensure pods only schedule on target nodes
        5. Wait for deployment to be created and verify initial pending pods
        6. Monitor pod scheduling status with timeout
        7. Verify all pods are scheduled on nodes in the target node group

        Expected Behavior:
        - Deployment is created successfully
        - Initially, some pods should be pending due to insufficient nodes
        - Cluster autoscaler should detect pending pods and scale up node group
        - All pods should eventually be scheduled within the timeout period
        - All scheduled pods should be on nodes in the target node group

        Raises:
            AssertionError: If pods are not scheduled within timeout or scheduled
                on wrong nodes
            subprocess.CalledProcessError: If kubectl commands fail
        """
        self.logger.info("🚀 Starting Cluster Autoscaler test...")

        # Get current nodes in target node group
        self.logger.info("🔍 Discovering nodes in target node group...")
        target_nodes, nodegroup_label_value = self._get_target_nodes()
        current_node_count = len(target_nodes)

        self.logger.info("📊 Found %d nodes in target node group", current_node_count)
        self.logger.info(
            "🏷️ Node group label: %s=%s",
            self.nodegroup_label_key,
            nodegroup_label_value,
        )

        # Calculate required replicas (current nodes + extra to trigger scaling)
        required_replicas = current_node_count + 1
        self.logger.info(
            "📈 Will create deployment with %d replicas (%d current nodes + 1 extra)",
            required_replicas,
            current_node_count,
        )

        # Read and prepare deployment manifest
        self.logger.debug(
            "📖 Reading deployment manifest from: %s", self.deployment_path
        )
        with open(self.deployment_path, encoding="utf-8") as f:
            manifest = f.read()
        self.logger.debug("✅ Deployment manifest loaded successfully")

        # Apply deployment manifest
        self.logger.info("📤 Creating deployment to trigger autoscaling...")

        self.command(
            f"kubectl --context {self.current_context} apply -f -",
            input=manifest
            % (
                self.RESOURCE_NAME,  # deployment name
                self.namespace,  # namespace
                self.RESOURCE_NAME,  # app label
                required_replicas,  # replicas count
                self.RESOURCE_NAME,  # selector matchLabels app
                self.RESOURCE_NAME,  # pod template app label
                json.dumps(
                    {self.nodegroup_label_key: nodegroup_label_value}
                ),  # nodeSelector
                self.RESOURCE_NAME,  # pod anti-affinity
            ),
        )
        self.logger.debug("✅ Deployment manifest applied successfully")

        # Wait for deployment to be created
        self.logger.info(
            "⏳ Waiting for deployment to be ready (%ds)...",
            self.DEPLOYMENT_CHECK_DELAY_SECONDS,
        )
        # Give k8s a moment to process the deployment
        time.sleep(self.DEPLOYMENT_CHECK_DELAY_SECONDS)

        # Check that there is 1 pod in pending state
        pods_cmd = (
            f"kubectl --context {self.current_context}"
            f" --namespace {self.namespace}"
            f" get pods"
            f" -l app={self.RESOURCE_NAME}"
            f" -o jsonpath='{{.items[*].status.phase}}'"
        )
        pod_phases = self.command(pods_cmd).split()
        self.assertEqual(
            pod_phases.count("Pending"),
            1,
            f"Expected 1 pod in pending state, got {pod_phases.count('Pending')}",
        )

        # Wait for all pods to be ready using kubectl wait
        self.logger.info(
            "👁️ Waiting for all %d pods to be ready (timeout: %ds)",
            required_replicas,
            self.TIMEOUT_SECONDS,
        )

        wait_cmd = (
            f"kubectl --context {self.current_context}"
            f" --namespace {self.namespace}"
            f" wait pod"
            f" -l app={self.RESOURCE_NAME}"
            f" --for=condition=Ready"
            f" --timeout={self.TIMEOUT_SECONDS}s"
        )

        self.command(wait_cmd)
        self.logger.debug(
            "✅ All %d pods are ready! Autoscaling successful.",
            required_replicas,
        )

        self.logger.info("✅ Cluster Autoscaler test completed successfully!")


if __name__ == "__main__":
    unittest.main()
