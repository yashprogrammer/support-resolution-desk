# Created for a demo and destroyed after it: everything here costs money while it exists.
terraform {
  required_version = ">= 1.10"
  required_providers {
    aws    = { source = "hashicorp/aws", version = "~> 6.0" }
    random = { source = "hashicorp/random", version = "~> 3.6" }
  }
  backend "s3" {}
}

provider "aws" {
  region = var.region
  default_tags { tags = { project = "support-desk", stack = "demo" } }
}

data "aws_caller_identity" "me" {}

data "terraform_remote_state" "base" {
  backend = "s3"
  config = {
    bucket = "desk-tfstate-${data.aws_caller_identity.me.account_id}"
    key    = "permanent.tfstate"
    region = var.region
  }
}

locals {
  name    = "desk"
  account = data.aws_caller_identity.me.account_id
  base    = data.terraform_remote_state.base.outputs
  zones   = ["${var.region}a", "${var.region}b"] # CloudFront private origins do not work in zone use1-az3
}
