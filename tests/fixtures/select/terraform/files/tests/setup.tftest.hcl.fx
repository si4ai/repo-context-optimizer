run "setup" {
  command = plan
  module {
    source = "./testing/setup"
  }
  assert {
    condition     = output.seed == "s"
    error_message = "the setup seed"
  }
}
