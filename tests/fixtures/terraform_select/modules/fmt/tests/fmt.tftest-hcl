variables {
  v = 1
}

run "brackets" {
  command = plan
  assert {
    condition     = output.text == "<1>"
    error_message = "fmt wraps the value"
  }
}
