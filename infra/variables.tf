variable "aws_region" {
  type    = string
  default = "eu-central-1"
}

variable "availability_zone" {
  type    = string
  default = "eu-central-1a"
}

variable "instance_name" {
  type    = string
  default = "nature30"
}

variable "blueprint_id" {
  type    = string
  default = "ubuntu_24_04"
}

# 2 GiB RAM / 2 vCPU. List the current offers with: aws lightsail get-bundles
variable "bundle_id" {
  type    = string
  default = "small_3_0"
}

variable "key_pair_name" {
  type    = string
  default = "default"
}

variable "ssh_allowed_cidrs" {
  type = list(string)
  validation {
    condition = length(var.ssh_allowed_cidrs) > 0 && alltrue([
      for cidr in var.ssh_allowed_cidrs :
      can(cidrnetmask(cidr)) && try(tonumber(split("/", cidr)[1]) > 0, false)
    ])
    error_message = "Provide at least one restricted IPv4 CIDR for SSH."
  }
}
