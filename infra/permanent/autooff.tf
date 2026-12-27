# ---------------------------------------------------------------- never leave it running by accident
resource "aws_budgets_budget" "monthly" {
  count        = var.budget_email == "" ? 0 : 1
  name         = "${local.name}-monthly"
  budget_type  = "COST"
  limit_amount = "20"
  limit_unit   = "USD"
  time_unit    = "MONTHLY"
  dynamic "notification" {
    for_each = [50, 100]
    content {
      comparison_operator        = "GREATER_THAN"
      threshold                  = notification.value
      threshold_type             = "PERCENTAGE"
      notification_type          = "ACTUAL"
      subscriber_email_addresses = [var.budget_email]
    }
  }
}

# A one-time timer (made by `demo.py up`) starts this job, which runs `demo.py down`. Your laptop can be closed.
resource "aws_iam_role" "off" {
  name = "${local.name}-auto-off"
  assume_role_policy = jsonencode({ Version = "2012-10-17", Statement = [{
    Effect = "Allow", Principal = { Service = "codebuild.amazonaws.com" }, Action = "sts:AssumeRole"
  }] })
}

resource "aws_iam_role_policy" "off" {
  name = "tear-down-the-demo"
  role = aws_iam_role.off.id
  policy = jsonencode({ Version = "2012-10-17", Statement = [
    {
      Sid = "ServicesTheTwoStacksUse", Effect = "Allow", Resource = "*",
      Action = ["ec2:*", "ecs:*", "elasticloadbalancing:*", "rds:*", "elasticache:*", "logs:*", "cloudwatch:*", "servicediscovery:*",
        "route53:*", "cloudfront:*", "cognito-idp:*", "ecr:*", "budgets:*", "codebuild:*", "scheduler:*",
      "bedrock:*Guardrail*", "bedrock:ListTagsForResource", "ssm:DescribeParameters", "sts:GetCallerIdentity"]
    },
    {
      Sid      = "OurParameters", Effect = "Allow", Action = "ssm:*",
      Resource = "arn:aws:ssm:${var.region}:${local.account}:parameter/support-desk/*"
    },
    {
      Sid      = "OurBuckets", Effect = "Allow", Action = "s3:*",
      Resource = ["arn:aws:s3:::${local.name}-*", "arn:aws:s3:::${local.name}-*/*"]
    },
    {
      Sid      = "OurRolesOnly", Effect = "Allow", Action = "iam:*",
      Resource = "arn:aws:iam::${local.account}:role/${local.name}-*"
    },
    {
      Sid = "ServiceLinkedRoles", Effect = "Allow", Action = "iam:CreateServiceLinkedRole", Resource = "*"
    }
  ] })
}

resource "aws_codebuild_project" "off" {
  name          = "${local.name}-auto-off"
  service_role  = aws_iam_role.off.arn
  build_timeout = 60
  artifacts { type = "NO_ARTIFACTS" }
  environment {
    compute_type = "BUILD_GENERAL1_SMALL"
    image        = "aws/codebuild/amazonlinux-x86_64-standard:5.0"
    type         = "LINUX_CONTAINER"
    environment_variable {
      name  = "TF_VAR_budget_email"
      value = var.budget_email
    }
  }
  source {
    type      = "S3"
    location  = "${local.name}-tfstate-${local.account}/ops/source.zip"
    buildspec = <<-YAML
      version: 0.2
      phases:
        install:
          runtime-versions:
            python: 3.12
          commands:
            - curl -sSLo tf.zip https://releases.hashicorp.com/terraform/1.17.0/terraform_1.17.0_linux_amd64.zip
            - unzip -o -q tf.zip terraform -d /usr/local/bin
            - pip install -q boto3
        build:
          commands:
            - python scripts/demo.py down
    YAML
  }
}

resource "aws_iam_role" "timer" {
  name = "${local.name}-timer"
  assume_role_policy = jsonencode({ Version = "2012-10-17", Statement = [{
    Effect = "Allow", Principal = { Service = "scheduler.amazonaws.com" }, Action = "sts:AssumeRole"
  }] })
}

resource "aws_iam_role_policy" "timer" {
  name   = "start-auto-off"
  role   = aws_iam_role.timer.id
  policy = jsonencode({ Version = "2012-10-17", Statement = [{ Effect = "Allow", Action = "codebuild:StartBuild", Resource = aws_codebuild_project.off.arn }] })
}
