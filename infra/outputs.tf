output "bucket" {
  description = "The website workflow's WEBSITE_BUCKET variable"
  value       = aws_s3_bucket.site.bucket
}

output "deploy_role_arn" {
  description = "The website workflow's WEBSITE_ROLE_ARN variable"
  value       = aws_iam_role.deploy.arn
}

output "distribution_domain_name" {
  value = aws_cloudfront_distribution.site.domain_name
}
