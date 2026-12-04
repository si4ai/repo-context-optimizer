# Regenerates the committed stubs under src/ (grpcio-tools); the audit stubs are built by the test itself.
cd "$(dirname "$0")" && "${PYTHON:-python3}" -m grpc_tools.protoc -Iprotos --python_out=src --pyi_out=src \
  shop/v1/common.proto shop/v1/order.proto shop/v1/user.proto
