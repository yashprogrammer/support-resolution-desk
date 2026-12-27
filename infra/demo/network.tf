# No NAT gateway: tasks have public addresses for outgoing calls, and nothing on the internet can call them.
resource "aws_vpc" "main" {
  cidr_block           = "10.20.0.0/16"
  enable_dns_hostnames = true
  tags                 = { Name = local.name }
}

resource "aws_internet_gateway" "main" { vpc_id = aws_vpc.main.id }

resource "aws_subnet" "public" {
  count             = 2
  vpc_id            = aws_vpc.main.id
  cidr_block        = "10.20.${count.index}.0/24"
  availability_zone = local.zones[count.index]
  tags              = { Name = "${local.name}-public-${count.index}" }
}

resource "aws_subnet" "private" {
  count             = 2
  vpc_id            = aws_vpc.main.id
  cidr_block        = "10.20.${count.index + 10}.0/24"
  availability_zone = local.zones[count.index]
  tags              = { Name = "${local.name}-private-${count.index}" }
}

resource "aws_route_table" "public" {
  vpc_id = aws_vpc.main.id
  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.main.id
  }
}

resource "aws_route_table_association" "public" {
  count          = 2
  subnet_id      = aws_subnet.public[count.index].id
  route_table_id = aws_route_table.public.id
}

# ---------------------------------------------------------------- who may talk to whom
locals {
  groups = ["alb", "api", "worker", "tools", "payments", "refund", "courier", "db", "cache"]
  # "to:from" = port
  paths = {
    "api:alb"         = 8200
    "tools:worker"    = 8201
    "payments:refund" = 8202 # only the refunds agent can reach the money
    "refund:worker"   = 8203
    "courier:worker"  = 8204
    "db:api"          = 5432
    "db:worker"       = 5432
    "db:tools"        = 5432
    "db:payments"     = 5432
    "db:refund"       = 5432 # the courier, being another company, has no path to our data
    "cache:api"       = 6379
    "cache:worker"    = 6379
  }
}

resource "aws_security_group" "g" {
  for_each    = toset(local.groups)
  name        = "${local.name}-${each.key}"
  description = "support desk ${each.key}"
  vpc_id      = aws_vpc.main.id
}

resource "aws_vpc_security_group_ingress_rule" "path" {
  for_each                     = local.paths
  security_group_id            = aws_security_group.g[split(":", each.key)[0]].id
  referenced_security_group_id = aws_security_group.g[split(":", each.key)[1]].id
  from_port                    = each.value
  to_port                      = each.value
  ip_protocol                  = "tcp"
}

data "aws_ec2_managed_prefix_list" "cloudfront" { name = "com.amazonaws.global.cloudfront.origin-facing" }

resource "aws_vpc_security_group_ingress_rule" "front" {
  security_group_id = aws_security_group.g["alb"].id
  prefix_list_id    = data.aws_ec2_managed_prefix_list.cloudfront.id
  from_port         = 80
  to_port           = 80
  ip_protocol       = "tcp"
}

resource "aws_vpc_security_group_egress_rule" "out" {
  for_each          = toset(["alb", "api", "worker", "tools", "payments", "refund", "courier"])
  security_group_id = aws_security_group.g[each.key].id
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "-1"
}

# ---------------------------------------------------------------- front load balancer, private
resource "aws_lb" "api" {
  name               = "${local.name}-api"
  internal           = true
  load_balancer_type = "application"
  subnets            = aws_subnet.private[*].id
  security_groups    = [aws_security_group.g["alb"].id]
  idle_timeout       = 120
}

resource "aws_lb_target_group" "api" {
  name                 = "${local.name}-api"
  port                 = 8200
  protocol             = "HTTP"
  target_type          = "ip"
  vpc_id               = aws_vpc.main.id
  deregistration_delay = 10
  health_check {
    path                = "/api/health"
    interval            = 15
    healthy_threshold   = 2
    unhealthy_threshold = 5
  }
}

resource "aws_lb_listener" "http" {
  load_balancer_arn = aws_lb.api.arn
  port              = 80
  protocol          = "HTTP"
  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.api.arn
  }
}
