output "demo_users" { value = var.demo_users }
output "alb_arn" { value = var.alb_arn }
output "alb_dns" { value = var.alb_dns }
output "url" { value = "https://${aws_cloudfront_distribution.site.domain_name}" }
output "distribution_id" { value = aws_cloudfront_distribution.site.id }
output "web_bucket" { value = aws_s3_bucket.web.id }
output "repository_url" { value = aws_ecr_repository.app.repository_url }
output "user_pool_id" { value = aws_cognito_user_pool.users.id }
output "user_pool_client_id" { value = aws_cognito_user_pool_client.api.id }
output "guardrail_id" { value = aws_bedrock_guardrail.desk.guardrail_id }
output "guardrail_version" { value = aws_bedrock_guardrail_version.live.version }
output "guardrail_arn" { value = aws_bedrock_guardrail.desk.guardrail_arn }
output "service_parameters" { value = { for k, p in aws_ssm_parameter.service : k => p.arn } }
output "demo_password_parameter" { value = aws_ssm_parameter.demo_password.arn }
output "off_project_arn" { value = aws_codebuild_project.off.arn }
output "timer_role_arn" { value = aws_iam_role.timer.arn }
output "knowledge_bucket" { value = aws_s3_bucket.knowledge.id }
