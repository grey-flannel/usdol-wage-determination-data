variable "domain" {
  type    = string
  default = "usdolwagedeterminations.com"
}

variable "redirect_domain" {
  description = "The site's earlier domain, which redirects to the primary one"
  type        = string
  default     = "usdol-wage-determinations.com"
}

variable "website_account_id" {
  type    = string
  default = "765826401107"
}

variable "website_profile" {
  type    = string
  default = "gfc-data"
}

variable "dns_account_id" {
  type    = string
  default = "435951944217"
}

variable "dns_profile" {
  type    = string
  default = "gfc-dns"
}

variable "github_repository" {
  description = "The repository whose website workflow deploys the site"
  type        = string
  default     = "grey-flannel/usdol-wage-determination-data"
}

variable "github_environment" {
  description = "The GitHub environment the deploy job runs in, which the deploy role trusts and nothing else"
  type        = string
  default     = "website"
}
