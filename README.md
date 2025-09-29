# Infrastructure Tests

This repository contains infrastructure testing tools and test suites for validating various DevOps components and workflows.

## Prerequisites

- **mise**
- **kubectl** configured with access to a Kubernetes cluster with the following contexts:
  - test-aws

Ensure to install required tools by `mise install`.

## Running the Tests

```bash
# Run all infrastructure tests for current context
mise test

# Run cluster-autoscaler tests for current context
mise test:cluster-autoscaler

# Run cluster-autoscaler tests for all contexts
mise test:cluster-autoscaler:all

# Alternative: Run directly with unittest for a specific test or options
python -m unittest -v cluster_autoscaler.test.ClusterAutoscaler.test_cluster_autoscaler
```

## Project Structure

```plaintext
infra-tests/
├── utils.py                           # Common utility functions
├── cluster_autoscaler/
│   ├── __init__.py                    # Python package marker
│   ├── test.py                        # Main test suite
│   └── deployment.yaml                # Test deployment manifest with affinity rules
└── README.md                          # This file
```

## Cluster Autoscaler Tests

### Cluster Autoscaler Overview

The `cluster-autoscaler` test suite validates:

1. **Node Discovery**: Automatically detects target node group
2. **Scaling Trigger**: Creates deployment that forces autoscaling by requiring more nodes
3. **Pod Scheduling**: Verifies pods are scheduled with proper affinity rules
4. **Scale Verification**: Confirms cluster autoscaler scales up the node group

### Cluster Autoscaler Test Components

#### Autoscaler Test (`test_cluster_autoscaler`)

- Discovers current nodes in target node group (EKS `main`)
- Creates deployment with `current_nodes + 1` replicas to trigger scaling
- Uses pod anti-affinity to force spreading across different nodes
- Uses node affinity to ensure pods only schedule on target node group
- Monitors pod scheduling with 5-minute timeout
- Verifies all pods eventually get scheduled and node group scales up

### Cluster Autoscaler Configuration

The tests use fixed configuration values:

- **Timeout**: 300 seconds (5 minutes) maximum wait time for autoscaling
- **Poll Interval**: 10 seconds status check interval
- **Extra Replicas**: 1 additional replica beyond current node count

### Node Group Detection

#### EKS Clusters

- **Label**: `eks.amazonaws.com/nodegroup`
- **Pattern**: `<cluster-name>_<nodegroup-name>_<version><digits>`
- **Target**: `main` nodegroup

### Cluster Autoscaler Test Resources

The test creates a temporary deployment with name `infra-tests-cluster-autoscaler`:

- Uses `registry.k8s.io/pause:3.9` image (minimal resource footprint)
- Requests 100m CPU and 128Mi memory per pod
- Configured with pod anti-affinity for node spreading
- Automatically cleaned up after test completion

## Troubleshooting

### Common Issues

1. Debugging: run the tests with `DEBUG=1` environment variable to see more detailed output.

1. **kubectl context not found**: Ensure your kubectl is configured and the context exists with the same names as in the `.mise.toml` file

1. **Cluster Autoscaler Issues**:
   - Verify cluster autoscaler is installed and running
   - Check node group has autoscaling enabled with proper min/max values
   - Ensure nodes have correct labels for target node group
   - Review cluster autoscaler logs if scaling doesn't occur
