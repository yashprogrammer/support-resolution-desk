# /// script
# requires-python = ">=3.11"
# dependencies = ["boto3"]
# ///
"""Switch the AWS demo on and off.

    uv run scripts/demo.py up                 # build, create, switch itself off after 3 hours
    uv run scripts/demo.py up --until 11:00   # ...or at a time on your clock
    uv run scripts/demo.py down               # delete everything that costs money
    uv run scripts/demo.py status
    uv run scripts/demo.py reset              # fresh demo data, without redeploying
    uv run scripts/demo.py articles           # after editing ./knowledge: upload to S3 and re-read
"""
import argparse
import base64
import datetime as dt
import io
import json
import mimetypes
import os
import pathlib
import subprocess
import time
import urllib.request
import zipfile

import boto3
from botocore.exceptions import ClientError

ROOT = pathlib.Path(__file__).resolve().parents[1]
REGION = "us-east-1"
SCHEDULE = "desk-auto-off"
ACCOUNT = boto3.client("sts", region_name=REGION).get_caller_identity()["Account"]
STATE_BUCKET = f"desk-tfstate-{ACCOUNT}"


def log(text: str) -> None:
    print(f"[{dt.datetime.now():%H:%M:%S}] {text}", flush=True)


def run(*command: str, cwd: pathlib.Path = ROOT, **kw) -> None:
    subprocess.run(command, cwd=cwd, check=True, **kw)


# ---------------------------------------------------------------- terraform
def state_bucket() -> None:
    s3 = boto3.client("s3", region_name=REGION)
    try:
        s3.head_bucket(Bucket=STATE_BUCKET)
    except ClientError:
        log("creating the bucket that holds Terraform's state")
        s3.create_bucket(Bucket=STATE_BUCKET)
        s3.put_bucket_versioning(Bucket=STATE_BUCKET, VersioningConfiguration={"Status": "Enabled"})
        s3.put_public_access_block(Bucket=STATE_BUCKET, PublicAccessBlockConfiguration=dict.fromkeys(
            ["BlockPublicAcls", "IgnorePublicAcls", "BlockPublicPolicy", "RestrictPublicBuckets"], True))


def terraform(stack: str, action: str, variables: dict | None = None) -> None:
    folder = ROOT / "infra" / stack
    run("terraform", "init", "-input=false", "-reconfigure", f"-backend-config=bucket={STATE_BUCKET}",
        f"-backend-config=key={stack}.tfstate", f"-backend-config=region={REGION}", "-backend-config=use_lockfile=true",
        cwd=folder, stdout=subprocess.DEVNULL)
    args = [f"-var={k}={v}" for k, v in (variables or {}).items()]
    log(f"terraform {action} ({stack})")
    run("terraform", action, "-input=false", "-auto-approve", "-compact-warnings", *args, cwd=folder)


def outputs(stack: str) -> dict:
    try:
        body = boto3.client("s3", region_name=REGION).get_object(Bucket=STATE_BUCKET, Key=f"{stack}.tfstate")["Body"].read()
    except ClientError:
        return {}
    return {k: v["value"] for k, v in json.loads(body).get("outputs", {}).items()}


def budget_email() -> str:
    """Send the $20 alert wherever your existing AWS budget alerts already go."""
    if os.getenv("TF_VAR_budget_email"):
        return os.environ["TF_VAR_budget_email"]
    budgets = boto3.client("budgets", region_name=REGION)
    for budget in budgets.describe_budgets(AccountId=ACCOUNT).get("Budgets", []):
        name = budget["BudgetName"]
        for note in budgets.describe_notifications_for_budget(AccountId=ACCOUNT, BudgetName=name).get("Notifications", []):
            subs = budgets.describe_subscribers_for_notification(AccountId=ACCOUNT, BudgetName=name, Notification=note)
            for sub in subs.get("Subscribers", []):
                if sub["SubscriptionType"] == "EMAIL":
                    return sub["Address"]
    return ""


def permanent(alb: dict, attach: bool = True) -> None:
    os.environ.setdefault("TF_VAR_budget_email", budget_email())
    terraform("permanent", "apply", {"alb_arn": alb.get("alb_arn", ""), "alb_dns": alb.get("alb_dns", ""),
                                     "attach": str(attach).lower()})


def have(*names: str) -> bool:
    ssm = boto3.client("ssm", region_name=REGION)
    found = ssm.get_parameters(Names=[f"/support-desk/{n}" for n in names])["Parameters"]
    return len(found) == len(names)


def key_flags() -> dict:
    flags = {"have_stripe": have("stripe_secret_key"),
             "have_resend": have("resend_api_key", "mail_to"),
             "have_langfuse": have("langfuse_public_key", "langfuse_secret_key", "langfuse_base_url")}
    if not flags["have_stripe"]:
        log("no Stripe key in Parameter Store: payments are pretend (run scripts/push_secrets.py, then `up` again)")
    if not flags["have_resend"]:
        log("no Resend key in Parameter Store: no refund emails (run scripts/push_secrets.py, then `up` again)")
    if not flags["have_langfuse"]:
        log("no Langfuse keys in Parameter Store: tracing is off")
    return {k: str(v).lower() for k, v in flags.items()}


# ---------------------------------------------------------------- what gets deployed
def push_image(repository: str) -> str:
    tag = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    token = boto3.client("ecr", region_name=REGION).get_authorization_token()["authorizationData"][0]
    user, password = base64.b64decode(token["authorizationToken"]).decode().split(":", 1)
    run("docker", "login", "--username", user, "--password-stdin", token["proxyEndpoint"], input=password.encode(),
        stdout=subprocess.DEVNULL)
    log("building and pushing the image")
    run("docker", "build", "--platform", "linux/arm64", "--provenance=false", "-q", "-t", f"{repository}:{tag}", ".")
    run("docker", "push", "-q", f"{repository}:{tag}")
    return tag


def push_web(bucket: str, distribution: str) -> None:
    web = ROOT / "web"
    if not (web / "node_modules").exists():
        run("npm", "ci", "--silent", cwd=web)
    run("npm", "run", "build", "--silent", cwd=web, stdout=subprocess.DEVNULL)
    s3 = boto3.client("s3", region_name=REGION)
    for path in sorted((web / "dist").rglob("*"), key=lambda p: p.name == "index.html"):
        if path.is_file():
            key = path.relative_to(web / "dist").as_posix()
            s3.upload_file(str(path), bucket, key, ExtraArgs={
                "ContentType": mimetypes.guess_type(path.name)[0] or "application/octet-stream",
                "CacheControl": "no-cache" if key == "index.html" else "public,max-age=31536000,immutable"})
    boto3.client("cloudfront").create_invalidation(DistributionId=distribution, InvalidationBatch={
        "Paths": {"Quantity": 1, "Items": ["/*"]}, "CallerReference": str(time.time())})


def push_knowledge(bucket: str) -> None:
    """Make the bucket hold exactly the Markdown files in ./knowledge."""
    s3 = boto3.client("s3", region_name=REGION)
    files = {path.relative_to(ROOT / "knowledge").as_posix(): path for path in (ROOT / "knowledge").glob("*/*.md")}
    if not files:
        raise SystemExit("no help articles in ./knowledge")
    for key, path in files.items():
        s3.upload_file(str(path), bucket, key, ExtraArgs={"ContentType": "text/markdown; charset=utf-8"})
    for found in s3.list_objects_v2(Bucket=bucket).get("Contents", []):
        if found["Key"] not in files:
            s3.delete_object(Bucket=bucket, Key=found["Key"])
    log(f"{len(files)} help articles in s3://{bucket}")


# ---------------------------------------------------------------- the timer
def upload_source() -> None:
    """The auto-off job runs these same files."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(ROOT / "scripts" / "demo.py", "scripts/demo.py")
        for path in (ROOT / "infra").rglob("*"):
            if path.is_file() and ".terraform" not in path.parts and path.suffix in (".tf", ".hcl"):
                z.write(path, path.relative_to(ROOT).as_posix())
    boto3.client("s3", region_name=REGION).put_object(Bucket=STATE_BUCKET, Key="ops/source.zip", Body=buffer.getvalue())


def set_timer(when: dt.datetime, base: dict) -> None:
    """One timer at the chosen time, and an hourly one after it in case that switch-off fails."""
    utc = when.astimezone(dt.UTC)
    target = {"Arn": base["off_project_arn"], "RoleArn": base["timer_role_arn"]}
    common = {"FlexibleTimeWindow": {"Mode": "OFF"}, "Target": target}
    scheduler = boto3.client("scheduler", region_name=REGION)
    for args in ({"Name": SCHEDULE, "ScheduleExpression": f"at({utc:%Y-%m-%dT%H:%M:%S})", "ScheduleExpressionTimezone": "UTC",
                  "ActionAfterCompletion": "DELETE", **common},
                 {"Name": f"{SCHEDULE}-retry", "ScheduleExpression": "rate(1 hour)", "StartDate": utc + dt.timedelta(hours=1), **common}):
        try:
            scheduler.create_schedule(**args)
        except scheduler.exceptions.ConflictException:
            scheduler.update_schedule(**args)
    log(f"it switches itself off at {when:%H:%M on %d %b}")


def clear_timer() -> None:
    scheduler = boto3.client("scheduler", region_name=REGION)
    for name in (SCHEDULE, f"{SCHEDULE}-retry"):
        try:
            scheduler.delete_schedule(Name=name)
        except ClientError:
            pass


def switch_off_time(args) -> dt.datetime:
    now = dt.datetime.now().astimezone()
    if not args.until:
        return now + dt.timedelta(hours=args.hours)
    hour, minute = map(int, args.until.split(":"))
    when = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    return when if when > now else when + dt.timedelta(days=1)


def healthy(url: str, seconds: int) -> bool:
    end = time.time() + seconds
    while time.time() < end:
        try:
            with urllib.request.urlopen(f"{url}/api/health", timeout=10) as reply:
                body = json.load(reply)
                log(f"healthy: {body}")
                return True
        except Exception:
            time.sleep(15)
    return False


# ---------------------------------------------------------------- commands
def up(args) -> None:
    when = switch_off_time(args)
    state_bucket()
    permanent(outputs("demo"))                     # keeps the private origin if a demo is already up
    base = outputs("permanent")
    upload_source()
    set_timer(when, base)                          # set first: a half-finished `up` also gets cleaned away
    tag = push_image(base["repository_url"])
    push_web(base["web_bucket"], base["distribution_id"])
    push_knowledge(base["knowledge_bucket"])
    terraform("demo", "apply", {"image_tag": tag, **key_flags()})
    permanent(outputs("demo"))                     # connect CloudFront to the new load balancer
    url = base["url"]
    log("waiting for the desk to answer")
    if not healthy(url, 900):
        raise SystemExit(f"{url} is not healthy. Look at the logs in CloudWatch, group /desk/api. `down` removes it all.")
    print(f"\nThe demo is on: {url}\n")


def leftovers() -> list[str]:
    found = []
    ec2, rds = boto3.client("ec2", region_name=REGION), boto3.client("rds", region_name=REGION)
    elb, cache = boto3.client("elbv2", region_name=REGION), boto3.client("elasticache", region_name=REGION)
    ecs = boto3.client("ecs", region_name=REGION)
    found += [f"database {d['DBInstanceIdentifier']}" for d in rds.describe_db_instances()["DBInstances"] if d["DBInstanceIdentifier"] == "desk"]
    found += [f"cache {c['ReplicationGroupId']}" for c in cache.describe_replication_groups()["ReplicationGroups"] if c["ReplicationGroupId"] == "desk"]
    found += [f"load balancer {b['LoadBalancerName']}" for b in elb.describe_load_balancers()["LoadBalancers"] if b["LoadBalancerName"] == "desk-api"]
    if any(c["status"] == "ACTIVE" for c in ecs.describe_clusters(clusters=["desk"])["clusters"]):
        found += [f"task {t}" for t in ecs.list_tasks(cluster="desk")["taskArns"]]
    found += [f"network {v['VpcId']}" for v in ec2.describe_vpcs(Filters=[{"Name": "tag:Name", "Values": ["desk"]}])["Vpcs"]]
    return found


def drop_cloudfront_leftovers() -> None:
    """CloudFront leaves a security group of its own in our network, which would block deleting the network."""
    ec2 = boto3.client("ec2", region_name=REGION)
    for vpc in ec2.describe_vpcs(Filters=[{"Name": "tag:Name", "Values": ["desk"]}])["Vpcs"]:
        groups = ec2.describe_security_groups(Filters=[{"Name": "vpc-id", "Values": [vpc["VpcId"]]}])["SecurityGroups"]
        for group in groups:
            if group["GroupName"].startswith("CloudFront-VPCOrigins"):
                try:
                    ec2.delete_security_group(GroupId=group["GroupId"])
                except ClientError as error:
                    log(f"CloudFront is still letting go ({error.response['Error']['Code']})")


def destroy_demo() -> None:
    for attempt in range(1, 5):
        drop_cloudfront_leftovers()
        try:
            terraform("demo", "destroy", key_flags())
            return
        except subprocess.CalledProcessError:
            if attempt == 4:
                raise
            log("trying again in three minutes")
            time.sleep(180)


def disconnect() -> bool:
    """Take the load balancer off CloudFront, then delete the private origin."""
    base = outputs("permanent")
    site = boto3.client("cloudfront").get_distribution(Id=base["distribution_id"])["Distribution"]["DistributionConfig"]
    hooked = any(origin["Id"] == "api" for origin in site["Origins"]["Items"])
    alb = outputs("demo") or {"alb_arn": base.get("alb_arn", ""), "alb_dns": base.get("alb_dns", "")}
    try:
        if hooked and alb.get("alb_arn"):
            permanent(alb, attach=False)
        permanent({})
        return True
    except subprocess.CalledProcessError:
        log("CloudFront did not let go yet")
        return False


def down(_args) -> None:
    state_bucket()
    if outputs("permanent"):
        clean = disconnect()
        destroy_demo()                             # this is what costs money: delete it even if CloudFront is slow
        if not clean and not disconnect():
            raise SystemExit("The demo is deleted but CloudFront still holds its old connection. Run `down` again in a while.")
    remaining = leftovers()
    if remaining:
        raise SystemExit(f"STILL THERE, check the AWS console: {remaining}")
    clear_timer()
    log("the demo is off; nothing that bills by the hour is left")


def status(_args) -> None:
    base = outputs("permanent")
    print("address:", base.get("url", "not created yet"))
    print("running:", leftovers() or "nothing")
    try:
        s = boto3.client("scheduler", region_name=REGION).get_schedule(Name=SCHEDULE)
        print("switches off:", s["ScheduleExpression"], "UTC")
    except ClientError:
        print("switches off: no timer set")


def one_off(command: list[str], doing: str) -> None:
    """Run one program once, inside the network, with the API's own image and settings."""
    ecs = boto3.client("ecs", region_name=REGION)
    service = ecs.describe_services(cluster="desk", services=["api"])["services"][0]
    task = ecs.run_task(cluster="desk", launchType="FARGATE", taskDefinition=service["taskDefinition"],
                        networkConfiguration=service["networkConfiguration"],
                        overrides={"containerOverrides": [{"name": "api", "command": command}]})
    arn = task["tasks"][0]["taskArn"]
    log(f"{doing} (about a minute)")
    ecs.get_waiter("tasks_stopped").wait(cluster="desk", tasks=[arn])
    code = ecs.describe_tasks(cluster="desk", tasks=[arn])["tasks"][0]["containers"][0].get("exitCode")
    if code != 0:
        raise SystemExit(f"{doing} failed with exit code {code}: see the log group /desk/api")


def reset(_args) -> None:
    push_knowledge(outputs("permanent")["knowledge_bucket"])
    one_off(["python", "-m", "desk.seed", "--reset"], "seeding again")
    log("the demo data is fresh")


def articles(_args) -> None:
    push_knowledge(outputs("permanent")["knowledge_bucket"])
    one_off(["python", "-m", "desk.knowledge"], "re-reading the help articles")
    log("the help articles are up to date")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["up", "down", "status", "reset", "articles"])
    parser.add_argument("--hours", type=float, default=3)
    parser.add_argument("--until", help="HH:MM on this computer's clock")
    args = parser.parse_args()
    {"up": up, "down": down, "status": status, "reset": reset, "articles": articles}[args.command](args)
