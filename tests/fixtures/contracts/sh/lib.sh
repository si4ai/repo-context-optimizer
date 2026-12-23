# Deploy the app.
deploy_app() {
  local target="$1"
  echo deploy "$target" "${2:-prod}"
}
# Print the version.
show_version() {
  echo 1.0
}
# Run every command given.
run_all() {
  for cmd in "$@"; do $cmd; done
}
