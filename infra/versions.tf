terraform {
  required_version = ">= 1.10"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.75"
    }
  }

  # Created once by hand (README.md, Website); backends can't take variables
  backend "s3" {
    bucket       = "usdol-wage-determinations-terraform-state"
    key          = "website.tfstate"
    region       = "us-east-1"
    profile      = "gfc-data"
    use_lockfile = true
  }
}

# The site: bucket, distribution, certificate and the deploy role. Everything CloudFront needs is in us-east-1.
provider "aws" {
  region              = "us-east-1"
  profile             = var.website_profile
  allowed_account_ids = [var.website_account_id]

  default_tags {
    tags = local.tags
  }
}

# The account holding the domain's hosted zone, for the certificate's validation records and the site's aliases
provider "aws" {
  alias               = "dns"
  region              = "us-east-1"
  profile             = var.dns_profile
  allowed_account_ids = [var.dns_account_id]

  default_tags {
    tags = local.tags
  }
}

locals {
  tags = {
    Project   = "usdol-wage-determination-data"
    ManagedBy = "Terraform"
  }
}
