variable "region" {
  type        = string
  default     = "us-west-2"
  description = "Where to deploy."
}

module "net" {
  source = "./mod"
}

locals {
  name = "shop"
}

output "region" {
  value = var.region
}
