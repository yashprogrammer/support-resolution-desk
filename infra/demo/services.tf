locals {
  image     = "${local.base.repository_url}:${var.image_tag}"
  redis_url = "rediss://${aws_elasticache_replication_group.main.primary_endpoint_address}:6379/0"

  service_keys = local.base.service_parameters
  outside_keys = "arn:aws:ssm:${var.region}:${local.account}:parameter/support-desk"
  stripe       = var.have_stripe ? { STRIPE_SECRET_KEY = "${local.outside_keys}/stripe_secret_key" } : {}
  langfuse = var.have_langfuse ? {
    LANGFUSE_PUBLIC_KEY = "${local.outside_keys}/langfuse_public_key"
    LANGFUSE_SECRET_KEY = "${local.outside_keys}/langfuse_secret_key"
    LANGFUSE_BASE_URL   = "${local.outside_keys}/langfuse_base_url"
  } : {}
  resend = var.have_resend ? {
    RESEND_API_KEY = "${local.outside_keys}/resend_api_key"
    MAIL_TO        = "${local.outside_keys}/mail_to"
  } : {}
  database = { DATABASE_URL = aws_ssm_parameter.database_url.arn }

  common = { APP_ENV = "aws", AWS_REGION = var.region }
  where = {
    TOOLS_URL        = "http://tools.desk.local:8201"
    PAYMENTS_URL     = "http://payments.desk.local:8202"
    REFUND_AGENT_URL = "http://refund.desk.local:8203"
    COURIER_URL      = "http://courier.desk.local:8204"
  }
  guardrail = { GUARDRAIL_ID = local.base.guardrail_id, GUARDRAIL_VERSION = local.base.guardrail_version }

  # Each service gets only the settings and keys it needs.
  services = {
    api = {
      command = ["python", "-m", "desk.api"], port = 8200, count = 1, cpu = 512, memory = 1024, models = true
      env = merge(local.common, {
        REDIS_URL            = local.redis_url, AUTH_MODE = "cognito", PAYMENTS_MODE = var.have_stripe ? "stripe" : "fake"
        COGNITO_USER_POOL_ID = local.base.user_pool_id, COGNITO_CLIENT_ID = local.base.user_pool_client_id
        DEMO_PERSONAS        = join(",", local.base.demo_users)
        KNOWLEDGE_BUCKET     = local.base.knowledge_bucket
      })
      secrets = merge(local.database, { DEMO_PASSWORD = local.base.demo_password_parameter })
    }
    worker = {
      command = ["python", "-m", "desk.worker"], port = 0, count = 2, cpu = 512, memory = 1024, models = true
      env     = merge(local.common, local.where, local.guardrail, { REDIS_URL = local.redis_url })
      secrets = merge(local.database, local.langfuse, {
        INTERNAL_SECRET  = local.service_keys.internal_secret
        TOOLS_KEY        = local.service_keys.tools_key
        REFUND_AGENT_KEY = local.service_keys.refund_agent_key
        COURIER_KEY      = local.service_keys.courier_key
      })
    }
    tools = {
      command = ["python", "-m", "desk.tools.app", "tools"], port = 8201, count = 1, cpu = 512, memory = 1024, models = true
      env     = local.common
      secrets = merge(local.database, local.resend, { INTERNAL_SECRET = local.service_keys.internal_secret, TOOLS_KEY = local.service_keys.tools_key })
    }
    payments = {
      command = ["python", "-m", "desk.tools.app", "payments"], port = 8202, count = 1, cpu = 256, memory = 512, models = false
      env     = merge(local.common, { PAYMENTS_MODE = var.have_stripe ? "stripe" : "fake" })
      secrets = merge(local.database, local.stripe, { INTERNAL_SECRET = local.service_keys.internal_secret, PAYMENTS_KEY = local.service_keys.payments_key })
    }
    refund = {
      command = ["python", "-m", "desk.agents.refund"], port = 8203, count = 1, cpu = 512, memory = 1024, models = true
      env     = merge(local.common, { PAYMENTS_URL = local.where.PAYMENTS_URL, REFUND_PUBLIC_URL = local.where.REFUND_AGENT_URL })
      secrets = merge(local.database, {
        INTERNAL_SECRET  = local.service_keys.internal_secret
        PAYMENTS_KEY     = local.service_keys.payments_key
        REFUND_AGENT_KEY = local.service_keys.refund_agent_key
      })
    }
    courier = {
      command = ["python", "-m", "desk.agents.courier"], port = 8204, count = 1, cpu = 256, memory = 512, models = true
      env     = merge(local.common, { COURIER_PUBLIC_URL = local.where.COURIER_URL })
      secrets = { COURIER_KEY = local.service_keys.courier_key }
    }
  }
  listening = { for k, s in local.services : k => s if s.port > 0 }
}

resource "aws_ecs_cluster" "main" { name = local.name }

resource "aws_service_discovery_private_dns_namespace" "main" {
  name = "desk.local"
  vpc  = aws_vpc.main.id
}

resource "aws_service_discovery_service" "s" {
  for_each      = { for k, s in local.listening : k => s if k != "api" }
  name          = each.key
  force_destroy = true
  dns_config {
    namespace_id   = aws_service_discovery_private_dns_namespace.main.id
    routing_policy = "MULTIVALUE"
    dns_records {
      type = "A"
      ttl  = 10
    }
  }
}

resource "aws_cloudwatch_log_group" "s" {
  for_each          = local.services
  name              = "/desk/${each.key}"
  retention_in_days = 3
}

# ---------------------------------------------------------------- permissions
locals {
  assume_task = jsonencode({ Version = "2012-10-17", Statement = [{
    Effect = "Allow", Principal = { Service = "ecs-tasks.amazonaws.com" }, Action = "sts:AssumeRole"
  }] })
}

resource "aws_iam_role" "start" {
  for_each           = local.services
  name               = "${local.name}-${each.key}-start"
  assume_role_policy = local.assume_task
}

resource "aws_iam_role_policy_attachment" "start" {
  for_each   = local.services
  role       = aws_iam_role.start[each.key].name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

resource "aws_iam_role_policy" "start_secrets" {
  for_each = local.services
  name     = "read-own-secrets"
  role     = aws_iam_role.start[each.key].id
  policy = jsonencode({ Version = "2012-10-17", Statement = [{
    Effect = "Allow", Action = "ssm:GetParameters", Resource = values(each.value.secrets)
  }] })
}

resource "aws_iam_role" "task" {
  for_each           = local.services
  name               = "${local.name}-${each.key}-task"
  assume_role_policy = local.assume_task
}

resource "aws_iam_role_policy" "models" {
  for_each = { for k, s in local.services : k => s if s.models }
  name     = "call-models"
  role     = aws_iam_role.task[each.key].id
  policy = jsonencode({ Version = "2012-10-17", Statement = [{
    Effect   = "Allow", Action = ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"],
    Resource = ["arn:aws:bedrock:*::foundation-model/*", "arn:aws:bedrock:*:${local.account}:inference-profile/*"]
  }] })
}

# The API (and the one-off tasks that use its settings) reads the help articles when it fills the search table.
resource "aws_iam_role_policy" "articles" {
  name = "read-help-articles"
  role = aws_iam_role.task["api"].id
  policy = jsonencode({ Version = "2012-10-17", Statement = [
    { Effect = "Allow", Action = "s3:ListBucket", Resource = "arn:aws:s3:::${local.base.knowledge_bucket}" },
    { Effect = "Allow", Action = "s3:GetObject", Resource = "arn:aws:s3:::${local.base.knowledge_bucket}/*" },
  ] })
}

resource "aws_iam_role_policy" "guardrail" {
  name = "apply-guardrail"
  role = aws_iam_role.task["worker"].id
  policy = jsonencode({ Version = "2012-10-17", Statement = [{
    Effect = "Allow", Action = "bedrock:ApplyGuardrail", Resource = local.base.guardrail_arn
  }] })
}

resource "aws_iam_role_policy" "sign_in" {
  name = "demo-sign-in"
  role = aws_iam_role.task["api"].id
  policy = jsonencode({ Version = "2012-10-17", Statement = [{
    Effect   = "Allow", Action = "cognito-idp:AdminInitiateAuth",
    Resource = "arn:aws:cognito-idp:${var.region}:${local.account}:userpool/${local.base.user_pool_id}"
  }] })
}

# ---------------------------------------------------------------- the services
resource "aws_ecs_task_definition" "s" {
  for_each                 = local.services
  family                   = "${local.name}-${each.key}"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = each.value.cpu
  memory                   = each.value.memory
  execution_role_arn       = aws_iam_role.start[each.key].arn
  task_role_arn            = aws_iam_role.task[each.key].arn
  runtime_platform {
    cpu_architecture        = "ARM64"
    operating_system_family = "LINUX"
  }
  container_definitions = jsonencode([{
    name         = each.key
    image        = local.image
    command      = each.value.command
    essential    = true
    environment  = [for k, v in each.value.env : { name = k, value = v }]
    secrets      = [for k, v in each.value.secrets : { name = k, valueFrom = v }]
    portMappings = each.value.port > 0 ? [{ containerPort = each.value.port, protocol = "tcp" }] : []
    healthCheck = {
      command = ["CMD", "python", "-c", each.value.port > 0 ?
        "import urllib.request; urllib.request.urlopen('http://127.0.0.1:${each.value.port}/health', timeout=4)" :
      "import time,sys; sys.exit(time.time()-float(open('/tmp/worker-alive').read()) > 180)"]
      interval = 30, timeout = 6, retries = 5, startPeriod = 300
    }
    logConfiguration = {
      logDriver = "awslogs"
      options   = { "awslogs-group" = "/desk/${each.key}", "awslogs-region" = var.region, "awslogs-stream-prefix" = each.key }
    }
  }])
}

resource "aws_ecs_service" "s" {
  for_each                           = local.services
  name                               = each.key
  cluster                            = aws_ecs_cluster.main.id
  task_definition                    = aws_ecs_task_definition.s[each.key].arn
  desired_count                      = each.value.count
  launch_type                        = "FARGATE"
  deployment_minimum_healthy_percent = 0
  deployment_maximum_percent         = 200
  health_check_grace_period_seconds  = each.key == "api" ? 300 : null

  network_configuration {
    subnets          = aws_subnet.public[*].id
    security_groups  = [aws_security_group.g[each.key].id]
    assign_public_ip = true
  }

  dynamic "load_balancer" {
    for_each = each.key == "api" ? [1] : []
    content {
      target_group_arn = aws_lb_target_group.api.arn
      container_name   = "api"
      container_port   = 8200
    }
  }

  dynamic "service_registries" {
    for_each = contains(keys(aws_service_discovery_service.s), each.key) ? [1] : []
    content { registry_arn = aws_service_discovery_service.s[each.key].arn }
  }

  depends_on = [aws_lb_listener.http, aws_iam_role_policy.articles, aws_iam_role_policy.start_secrets, aws_iam_role_policy_attachment.start,
  aws_vpc_security_group_egress_rule.out, aws_route_table_association.public]
}

# ---------------------------------------------------------------- tell me when it breaks
resource "aws_cloudwatch_log_metric_filter" "job_failed" {
  name           = "${local.name}-job-failed"
  log_group_name = aws_cloudwatch_log_group.s["worker"].name
  pattern        = "?ERROR ?Traceback"
  metric_transformation {
    name      = "WorkerErrors"
    namespace = "Desk"
    value     = "1"
  }
}

resource "aws_cloudwatch_metric_alarm" "worker_errors" {
  alarm_name          = "${local.name}-worker-errors"
  namespace           = "Desk"
  metric_name         = "WorkerErrors"
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
}

resource "aws_cloudwatch_metric_alarm" "api_down" {
  alarm_name          = "${local.name}-api-unhealthy"
  namespace           = "AWS/ApplicationELB"
  metric_name         = "HealthyHostCount"
  dimensions          = { LoadBalancer = aws_lb.api.arn_suffix, TargetGroup = aws_lb_target_group.api.arn_suffix }
  statistic           = "Minimum"
  period              = 60
  evaluation_periods  = 3
  threshold           = 1
  comparison_operator = "LessThanThreshold"
  treat_missing_data  = "breaching"
}
