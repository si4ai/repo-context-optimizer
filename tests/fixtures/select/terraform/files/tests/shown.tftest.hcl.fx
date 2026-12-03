run "shown" {
  command = plan
  assert {
    condition     = output.shown == "<6>"
    error_message = "math doubles, fmt wraps"
  }
}
