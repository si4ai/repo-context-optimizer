# Root module: math then fmt.
module "math" {
  source = "./modules/math"
  x      = var.n
}

module "fmt" {
  source = "./modules/fmt"
  v      = module.math.double
}
