schema: schema.graphql
documents: "src/**/*.graphql"
generates:
  src/gql/client.py:
    plugins:
      - python
