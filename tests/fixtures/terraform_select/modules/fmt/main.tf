variable "v" {
  type = number
}

output "text" {
  value = "<${var.v}>"
}
