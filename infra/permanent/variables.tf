variable "region" { default = "us-east-1" }
variable "alb_arn" {
  default     = ""
  description = "Load balancer of the running demo, or empty when it is off."
}
variable "alb_dns" { default = "" }
variable "attach" {
  type        = bool
  default     = true
  description = "false unhooks the load balancer from CloudFront before it is deleted."
}
variable "demo_users" {
  type        = list(string)
  default     = ["maya", "sam"] # add "leo", "priya" to show the second shop
  description = "Which of the ready-made people get a sign-in."
}
variable "budget_email" {
  default   = ""
  sensitive = true
}
