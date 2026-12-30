# Kept between demos: these cost close to nothing, and keeping them keeps the web address the same.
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
  default_tags { tags = { project = "support-desk", stack = "permanent" } }
}

data "aws_caller_identity" "me" {}

locals {
  name    = "desk"
  account = data.aws_caller_identity.me.account_id
  api_on  = var.alb_arn != ""
  # Unhooking and deleting the private origin must be two applies: CloudFront refuses to delete one that is in use.
  attached = local.api_on && var.attach
}

# ---------------------------------------------------------------- images and web files
resource "aws_ecr_repository" "app" {
  name                 = local.name
  force_delete         = true
  image_tag_mutability = "MUTABLE"
  image_scanning_configuration { scan_on_push = true }
}

resource "aws_ecr_lifecycle_policy" "app" {
  repository = aws_ecr_repository.app.name
  policy = jsonencode({ rules = [{
    rulePriority = 1, description = "keep the last two images",
    selection    = { tagStatus = "any", countType = "imageCountMoreThan", countNumber = 2 },
    action       = { type = "expire" }
  }] })
}

resource "aws_s3_bucket" "web" {
  bucket        = "${local.name}-web-${local.account}"
  force_destroy = true
}

resource "aws_s3_bucket_public_access_block" "web" {
  bucket                  = aws_s3_bucket.web.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# The shops' help articles (the Markdown files in ./knowledge). `demo.py` uploads them; the desk reads them from here.
resource "aws_s3_bucket" "knowledge" {
  bucket        = "${local.name}-knowledge-${local.account}"
  force_destroy = true
}

resource "aws_s3_bucket_public_access_block" "knowledge" {
  bucket                  = aws_s3_bucket.knowledge.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# ---------------------------------------------------------------- the front door
resource "aws_cloudfront_origin_access_control" "web" {
  name                              = "${local.name}-web"
  origin_access_control_origin_type = "s3"
  signing_behavior                  = "always"
  signing_protocol                  = "sigv4"
}

data "aws_cloudfront_cache_policy" "off" { name = "Managed-CachingDisabled" }
data "aws_cloudfront_cache_policy" "on" { name = "Managed-CachingOptimized" }
data "aws_cloudfront_origin_request_policy" "api" { name = "Managed-AllViewerExceptHostHeader" }
data "aws_cloudfront_response_headers_policy" "secure" { name = "Managed-SecurityHeadersPolicy" }

# A private path to the load balancer of the current demo. It exists only while a demo is up.
resource "aws_cloudfront_vpc_origin" "api" {
  count = local.api_on ? 1 : 0
  vpc_origin_endpoint_config {
    name                   = "${local.name}-api"
    arn                    = var.alb_arn
    http_port              = 80
    https_port             = 443
    origin_protocol_policy = "http-only"
    origin_ssl_protocols {
      items    = ["TLSv1.2"]
      quantity = 1
    }
  }
}

resource "aws_cloudfront_distribution" "site" {
  enabled             = true
  comment             = "Support resolution desk"
  default_root_object = "index.html"
  price_class         = "PriceClass_200"
  http_version        = "http2and3"

  origin {
    origin_id                = "web"
    domain_name              = aws_s3_bucket.web.bucket_regional_domain_name
    origin_access_control_id = aws_cloudfront_origin_access_control.web.id
  }

  dynamic "origin" {
    for_each = local.attached ? [1] : []
    content {
      origin_id   = "api"
      domain_name = var.alb_dns
      vpc_origin_config {
        vpc_origin_id       = aws_cloudfront_vpc_origin.api[0].id
        origin_read_timeout = 60
      }
    }
  }

  default_cache_behavior {
    target_origin_id           = "web"
    viewer_protocol_policy     = "redirect-to-https"
    allowed_methods            = ["GET", "HEAD"]
    cached_methods             = ["GET", "HEAD"]
    cache_policy_id            = data.aws_cloudfront_cache_policy.on.id
    response_headers_policy_id = data.aws_cloudfront_response_headers_policy.secure.id
    compress                   = true
  }

  dynamic "ordered_cache_behavior" {
    for_each = local.attached ? [1] : []
    content {
      path_pattern             = "/api/*"
      target_origin_id         = "api"
      viewer_protocol_policy   = "https-only"
      allowed_methods          = ["GET", "HEAD", "OPTIONS", "PUT", "POST", "PATCH", "DELETE"]
      cached_methods           = ["GET", "HEAD"]
      cache_policy_id          = data.aws_cloudfront_cache_policy.off.id
      origin_request_policy_id = data.aws_cloudfront_origin_request_policy.api.id
      compress                 = false # live replies must not be buffered
    }
  }

  restrictions {
    geo_restriction { restriction_type = "none" }
  }
  viewer_certificate { cloudfront_default_certificate = true }
}

resource "aws_s3_bucket_policy" "web" {
  bucket = aws_s3_bucket.web.id
  policy = jsonencode({ Version = "2012-10-17", Statement = [{
    Effect    = "Allow", Principal = { Service = "cloudfront.amazonaws.com" },
    Action    = "s3:GetObject", Resource = "${aws_s3_bucket.web.arn}/*",
    Condition = { StringEquals = { "AWS:SourceArn" = aws_cloudfront_distribution.site.arn } }
  }] })
}
