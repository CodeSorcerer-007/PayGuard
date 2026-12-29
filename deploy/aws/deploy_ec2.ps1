# PayGuard AWS EC2 Deployment (ap-south-1, Amazon Linux 2023, Nginx + systemd + SQLite on EBS gp3)
# Runs in SIGNER_MODE=simulator (cloud demo only — physical ESP32 USB requires local Pi/laptop).
# Hardened: IMDSv2 required, port 22 closed (SSM Session Manager instead), encrypted EBS,
# private S3 deployment bucket, PG_LOCAL_DEMO_BOOTSTRAP=false (token login required).

param(
    [string]$Region = "ap-south-1",
    [string]$InstanceType = "t3.micro",
    [string]$StackName = "payguard-demo"
)

$ErrorActionPreference = "Continue"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
Set-Location $RepoRoot

function Write-JsonTemp([string]$Name, [string]$Json) {
    $Path = Join-Path $env:TEMP $Name
    [System.IO.File]::WriteAllText($Path, $Json, [System.Text.UTF8Encoding]::new($false))
    return $Path
}

function Invoke-Aws([string[]]$AwsArgs) {
    $out = & aws @AwsArgs 2>&1
    $code = $LASTEXITCODE
    return @{ Code = $code; Output = ($out | Out-String).Trim() }
}

$AccountId = (aws sts get-caller-identity --query Account --output text).Trim()
if ($LASTEXITCODE -ne 0 -or -not $AccountId) { throw "AWS CLI is not authenticated." }
$Bucket = "$StackName-assets-$AccountId-$Region"
$RoleName = "$StackName-ec2-role"
$ProfileName = "$StackName-ec2-profile"
$SgName = "$StackName-sg"
$TarPath = Join-Path $env:TEMP "$StackName-bundle.tar.gz"
$KeyName = "payguard-bundle.tar.gz"

Write-Host "[1/7] Building clean deployment archive (excluding .venv, node_modules, data, firmware/.pio)..."
if (Test-Path $TarPath) { Remove-Item -Force $TarPath }
tar -czf $TarPath `
    --exclude="data" `
    --exclude=".venv" `
    --exclude="web/node_modules" `
    --exclude="firmware/.pio" `
    --exclude=".git" `
    --exclude=".pytest_cache" `
    --exclude=".ruff_cache" `
    --exclude="__pycache__" `
    --exclude="*.pyc" `
    --exclude=".env" `
    payguard web/dist protocol samples deploy pyproject.toml requirements.txt requirements.lock.txt README.md
if ($LASTEXITCODE -ne 0) { throw "tar archive creation failed." }

Write-Host "[2/7] Ensuring private encrypted S3 deployment bucket: $Bucket"
$head = Invoke-Aws @("s3api", "head-bucket", "--bucket", $Bucket, "--region", $Region)
if ($head.Code -ne 0) {
    $r = Invoke-Aws @("s3api", "create-bucket", "--bucket", $Bucket, "--region", $Region, "--create-bucket-configuration", "LocationConstraint=$Region")
    if ($r.Code -ne 0) { throw "create-bucket failed: $($r.Output)" }
}
$PubBlockFile = Write-JsonTemp "pg-pubblock.json" '{"BlockPublicAcls":true,"IgnorePublicAcls":true,"BlockPublicPolicy":true,"RestrictPublicBuckets":true}'
$SseFile = Write-JsonTemp "pg-sse.json" '{"Rules":[{"ApplyServerSideEncryptionByDefault":{"SSEAlgorithm":"AES256"}}]}'
$r = Invoke-Aws @("s3api", "put-public-access-block", "--bucket", $Bucket, "--public-access-block-configuration", "file://$PubBlockFile")
if ($r.Code -ne 0) { throw "put-public-access-block failed: $($r.Output)" }
$r = Invoke-Aws @("s3api", "put-bucket-encryption", "--bucket", $Bucket, "--server-side-encryption-configuration", "file://$SseFile")
if ($r.Code -ne 0) { throw "put-bucket-encryption failed: $($r.Output)" }
Remove-Item -Force $PubBlockFile, $SseFile

$r = Invoke-Aws @("s3", "cp", $TarPath, "s3://$Bucket/$KeyName", "--region", $Region, "--only-show-errors")
if ($r.Code -ne 0) { throw "s3 cp failed: $($r.Output)" }
Remove-Item -Force $TarPath

Write-Host "[3/7] Ensuring least-privilege IAM role & instance profile: $RoleName"
$TrustFile = Write-JsonTemp "pg-trust.json" '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"ec2.amazonaws.com"},"Action":"sts:AssumeRole"}]}'
$PolFile = Write-JsonTemp "pg-s3-policy.json" ('{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Action":["s3:GetObject"],"Resource":"arn:aws:s3:::' + $Bucket + '/' + $KeyName + '"}]}')

if ((Invoke-Aws @("iam", "get-role", "--role-name", $RoleName)).Code -ne 0) {
    $r = Invoke-Aws @("iam", "create-role", "--role-name", $RoleName, "--assume-role-policy-document", "file://$TrustFile")
    if ($r.Code -ne 0) { throw "create-role failed: $($r.Output)" }
}
$r = Invoke-Aws @("iam", "attach-role-policy", "--role-name", $RoleName, "--policy-arn", "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore")
if ($r.Code -ne 0) { throw "attach-role-policy failed: $($r.Output)" }
$r = Invoke-Aws @("iam", "put-role-policy", "--role-name", $RoleName, "--policy-name", "PayGuardReadBundle", "--policy-document", "file://$PolFile")
if ($r.Code -ne 0) { throw "put-role-policy failed: $($r.Output)" }

if ((Invoke-Aws @("iam", "get-instance-profile", "--instance-profile-name", $ProfileName)).Code -ne 0) {
    $r = Invoke-Aws @("iam", "create-instance-profile", "--instance-profile-name", $ProfileName)
    if ($r.Code -ne 0) { throw "create-instance-profile failed: $($r.Output)" }
    $r = Invoke-Aws @("iam", "add-role-to-instance-profile", "--instance-profile-name", $ProfileName, "--role-name", $RoleName)
    if ($r.Code -ne 0) { throw "add-role-to-instance-profile failed: $($r.Output)" }
    Write-Host "Waiting 12s for IAM instance profile propagation..."
    Start-Sleep -Seconds 12
}
Remove-Item -Force $TrustFile, $PolFile

Write-Host "[4/7] Resolving default VPC, public subnet, and latest Amazon Linux 2023 AMI..."
$VpcId = (aws ec2 describe-vpcs --region $Region --filters "Name=isDefault,Values=true" --query "Vpcs[0].VpcId" --output text).Trim()
$SubnetId = (aws ec2 describe-subnets --region $Region --filters "Name=vpc-id,Values=$VpcId" "Name=map-public-ip-on-launch,Values=true" --query "Subnets[0].SubnetId" --output text).Trim()
$AmiId = (aws ssm get-parameter --region $Region --name "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64" --query "Parameter.Value" --output text).Trim()

Write-Host "[5/7] Ensuring Security Group $SgName (TCP/80 open only; NO SSH port 22)..."
$sgRes = Invoke-Aws @("ec2", "describe-security-groups", "--region", $Region, "--filters", "Name=group-name,Values=$SgName", "Name=vpc-id,Values=$VpcId", "--query", "SecurityGroups[0].GroupId", "--output", "text")
$SgId = if ($sgRes.Code -eq 0) { $sgRes.Output } else { "" }
if (-not $SgId -or $SgId -eq "None") {
    $SgId = (aws ec2 create-security-group --region $Region --group-name $SgName --description "PayGuard cloud simulator demo (HTTP 80 only, SSM managed)" --vpc-id $VpcId --query GroupId --output text).Trim()
    if ($LASTEXITCODE -ne 0) { throw "create-security-group failed." }
    $r = Invoke-Aws @("ec2", "authorize-security-group-ingress", "--region", $Region, "--group-id", $SgId, "--protocol", "tcp", "--port", "80", "--cidr", "0.0.0.0/0")
    if ($r.Code -ne 0) { throw "authorize-security-group-ingress failed: $($r.Output)" }
}

Write-Host "[6/7] Preparing EC2 user-data bootstrap script..."
$TplPath = Join-Path $PSScriptRoot "userdata.sh.tpl"
$UserData = [System.IO.File]::ReadAllText($TplPath)
$UserData = $UserData.Replace("__BUCKET__", $Bucket).Replace("__KEY__", $KeyName).Replace("__REGION__", $Region)
$UserData = $UserData -replace "`r`n", "`n"
$UserDataFile = Join-Path $env:TEMP "payguard-userdata.sh"
[System.IO.File]::WriteAllText($UserDataFile, $UserData, [System.Text.UTF8Encoding]::new($false))

$BdmFile = Write-JsonTemp "pg-bdm.json" '[{"DeviceName":"/dev/xvda","Ebs":{"VolumeSize":16,"VolumeType":"gp3","Encrypted":true}}]'
$TagFile = Write-JsonTemp "pg-tags.json" ('[{"ResourceType":"instance","Tags":[{"Key":"Name","Value":"' + $StackName + '"},{"Key":"Project","Value":"PayGuard"},{"Key":"Mode","Value":"simulator"}]}]')

Write-Host "[7/7] Launching EC2 instance ($InstanceType, AMI $AmiId, encrypted 16GB gp3)..."
$InstanceId = (aws ec2 run-instances `
    --region $Region `
    --image-id $AmiId `
    --instance-type $InstanceType `
    --subnet-id $SubnetId `
    --security-group-ids $SgId `
    --iam-instance-profile "Name=$ProfileName" `
    --metadata-options "HttpTokens=required,HttpPutResponseHopLimit=1,HttpEndpoint=enabled" `
    --block-device-mappings "file://$BdmFile" `
    --user-data "file://$UserDataFile" `
    --tag-specifications "file://$TagFile" `
    --query "Instances[0].InstanceId" `
    --output text).Trim()
$runCode = $LASTEXITCODE
Remove-Item -Force $UserDataFile, $BdmFile, $TagFile
if ($runCode -ne 0 -or -not $InstanceId) { throw "run-instances failed." }

Write-Host "Launched InstanceId: $InstanceId — waiting for running state..."
aws ec2 wait instance-running --region $Region --instance-ids $InstanceId
$PublicIp = (aws ec2 describe-instances --region $Region --instance-ids $InstanceId --query "Reservations[0].Instances[0].PublicIpAddress" --output text).Trim()

$Info = @{
    stack_name  = $StackName
    region      = $Region
    account_id  = $AccountId
    instance_id = $InstanceId
    public_ip   = $PublicIp
    url         = "http://$PublicIp"
    bucket      = $Bucket
    sg_id       = $SgId
    role_name   = $RoleName
    profile     = $ProfileName
}
$StateDir = Join-Path $RepoRoot "data\aws"
New-Item -ItemType Directory -Force -Path $StateDir | Out-Null
$Info | ConvertTo-Json -Depth 3 | Set-Content -Path (Join-Path $StateDir "$StackName.json") -Encoding UTF8

Write-Host ""
Write-Host "=== PayGuard EC2 Launched ==="
Write-Host "Instance ID : $InstanceId"
Write-Host "Public URL  : http://$PublicIp"
Write-Host "S3 Bucket   : $Bucket (private)"
Write-Host "State file  : data\aws\$StackName.json"
Write-Host "Note: Bootstrap takes ~2-3 minutes. Verify /api/health and retrieve tokens via SSM."
