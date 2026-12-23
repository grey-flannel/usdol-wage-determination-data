data "aws_route53_zone" "site" {
  provider = aws.dns
  for_each = toset([var.domain, var.redirect_domain])
  name     = each.value
}

resource "aws_acm_certificate" "site" {
  domain_name               = var.domain
  subject_alternative_names = setsubtract(local.aliases, [var.domain])
  validation_method         = "DNS"

  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_route53_record" "certificate_validation" {
  provider = aws.dns
  for_each = {
    for option in aws_acm_certificate.site.domain_validation_options : option.domain_name => option
  }
  zone_id = data.aws_route53_zone.site[trimprefix(each.key, "www.")].zone_id
  name    = each.value.resource_record_name
  type    = each.value.resource_record_type
  records = [each.value.resource_record_value]
  ttl     = 300
}

resource "aws_acm_certificate_validation" "site" {
  certificate_arn         = aws_acm_certificate.site.arn
  validation_record_fqdns = [for record in aws_route53_record.certificate_validation : record.fqdn]
}

resource "aws_route53_record" "site" {
  provider = aws.dns
  for_each = {
    for pair in setproduct(local.aliases, ["A", "AAAA"]) : "${pair[0]} ${pair[1]}" => {
      name = pair[0]
      type = pair[1]
    }
  }
  zone_id = data.aws_route53_zone.site[trimprefix(each.value.name, "www.")].zone_id
  name    = each.value.name
  type    = each.value.type

  alias {
    name                   = aws_cloudfront_distribution.site.domain_name
    zone_id                = aws_cloudfront_distribution.site.hosted_zone_id
    evaluate_target_health = false
  }
}

# Proves to Google Search Console that the domain is ours. Google checks again from time to time, so it has to stay.
resource "aws_route53_record" "google_verification" {
  provider = aws.dns
  zone_id  = data.aws_route53_zone.site[var.domain].zone_id
  name     = var.domain
  type     = "TXT"
  records  = ["google-site-verification=gGhEfscXVbdvdcsOKgRhTnlnfRXqXECw1rWiilCvj44"]
  ttl      = 300
}
