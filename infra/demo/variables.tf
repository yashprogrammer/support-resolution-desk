variable "region" { default = "us-east-1" }
variable "image_tag" { default = "latest" }
variable "have_stripe" {
  type    = bool
  default = false
}
variable "have_resend" {
  type    = bool
  default = false
}
variable "have_langfuse" {
  type    = bool
  default = false
}
