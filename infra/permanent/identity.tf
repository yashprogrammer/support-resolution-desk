# ---------------------------------------------------------------- sign-in: ready-made demo users
resource "aws_cognito_user_pool" "users" {
  name = local.name
  admin_create_user_config { allow_admin_create_user_only = true }
  password_policy {
    minimum_length    = 16
    require_lowercase = true
    require_numbers   = true
    require_uppercase = true
    require_symbols   = false
  }
  dynamic "schema" {
    for_each = ["shop", "who", "role"]
    content {
      name                = schema.value
      attribute_data_type = "String"
      mutable             = true
      string_attribute_constraints {
        min_length = 1
        max_length = 64
      }
    }
  }
}

resource "aws_cognito_user_pool_client" "api" {
  name                          = "${local.name}-api"
  user_pool_id                  = aws_cognito_user_pool.users.id
  explicit_auth_flows           = ["ALLOW_ADMIN_USER_PASSWORD_AUTH", "ALLOW_REFRESH_TOKEN_AUTH"]
  id_token_validity             = 8
  prevent_user_existence_errors = "ENABLED"
  read_attributes               = ["name", "custom:shop", "custom:who", "custom:role"]
  token_validity_units { id_token = "hours" }
}

# Nobody types this password: the API uses it behind the "Try as ..." buttons.
resource "random_password" "demo" {
  length      = 32
  special     = false
  min_lower   = 2
  min_upper   = 2
  min_numeric = 2
}

locals {
  everyone = {
    maya  = { name = "Maya Rao", shop = "northwind", role = "customer" }
    leo   = { name = "Leo Martins", shop = "bluebell", role = "customer" }
    sam   = { name = "Sam (Northwind support)", shop = "northwind", role = "staff" }
    priya = { name = "Priya (Bluebell support)", shop = "bluebell", role = "staff" }
  }
  people = { for k, v in local.everyone : k => v if contains(var.demo_users, k) }
}

resource "aws_cognito_user" "demo" {
  for_each       = local.people
  user_pool_id   = aws_cognito_user_pool.users.id
  username       = each.key
  password       = random_password.demo.result
  message_action = "SUPPRESS"
  attributes = {
    name          = each.value.name
    "custom:shop" = each.value.shop
    "custom:who"  = each.key
    "custom:role" = each.value.role
  }
}

# ---------------------------------------------------------------- keys between our own services
resource "random_password" "service" {
  for_each = toset(["internal_secret", "tools_key", "payments_key", "refund_agent_key", "courier_key"])
  length   = 48
  special  = false
}

resource "aws_ssm_parameter" "service" {
  for_each = random_password.service
  name     = "/support-desk/service/${each.key}"
  type     = "SecureString"
  value    = each.value.result
}

resource "aws_ssm_parameter" "demo_password" {
  name  = "/support-desk/service/demo_password"
  type  = "SecureString"
  value = random_password.demo.result
}

# ---------------------------------------------------------------- content filter
resource "aws_bedrock_guardrail" "desk" {
  name                      = local.name
  blocked_input_messaging   = "blocked"
  blocked_outputs_messaging = "blocked"

  content_policy_config {
    filters_config {
      type            = "PROMPT_ATTACK"
      input_strength  = "MEDIUM"
      output_strength = "NONE"
    }
    dynamic "filters_config" {
      for_each = ["HATE", "INSULTS", "SEXUAL", "VIOLENCE", "MISCONDUCT"]
      content {
        type            = filters_config.value
        input_strength  = "MEDIUM"
        output_strength = "MEDIUM"
      }
    }
  }

  sensitive_information_policy_config {
    dynamic "pii_entities_config" {
      for_each = ["CREDIT_DEBIT_CARD_NUMBER", "CREDIT_DEBIT_CARD_CVV", "US_SOCIAL_SECURITY_NUMBER", "PASSWORD"]
      content {
        type   = pii_entities_config.value
        action = "BLOCK"
      }
    }
  }
}

resource "aws_bedrock_guardrail_version" "live" {
  guardrail_arn = aws_bedrock_guardrail.desk.guardrail_arn
  description   = "used by the demo"
}
