# Tear down PayGuard AWS EC2 deployment created by deploy_ec2.ps1
param(
    [string]$Region = "ap-south-1",
    [string]$StackName = "payguard-demo"
)

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$StateFile = Join-Path $RepoRoot "data\aws\$StackName.json"
if (-not (Test-Path $StateFile)) { throw "State file not found: $StateFile" }
$Info = Get-Content $StateFile | ConvertFrom-Json

Write-Host "Terminating EC2 instance $($Info.instance_id)..."
aws ec2 terminate-instances --region $Region --instance-ids $Info.instance_id | Out-Null
aws ec2 wait instance-terminated --region $Region --instance-ids $Info.instance_id

Write-Host "Deleting Security Group $($Info.sg_id)..."
aws ec2 delete-security-group --region $Region --group-id $Info.sg_id 2>$null | Out-Null

Write-Host "Removing private S3 bucket $($Info.bucket)..."
aws s3 rb "s3://$($Info.bucket)" --force --region $Region 2>$null | Out-Null

Write-Host "Removing IAM role & instance profile $($Info.role_name)..."
aws iam remove-role-from-instance-profile --instance-profile-name $Info.profile --role-name $Info.role_name 2>$null | Out-Null
aws iam delete-instance-profile --instance-profile-name $Info.profile 2>$null | Out-Null
aws iam delete-role-policy --role-name $Info.role_name --policy-name "PayGuardReadBundle" 2>$null | Out-Null
aws iam detach-role-policy --role-name $Info.role_name --policy-arn "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore" 2>$null | Out-Null
aws iam delete-role --role-name $Info.role_name 2>$null | Out-Null

Remove-Item -Force $StateFile
Write-Host "Teardown complete."
