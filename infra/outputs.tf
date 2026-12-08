output "public_ipv4" {
  value = aws_lightsail_static_ip.node.ip_address
}

output "ssh_command" {
  value = "ssh ubuntu@${aws_lightsail_static_ip.node.ip_address}"
}

output "sslip_host" {
  description = "Free DNS name pointing at the static IP, usable as PUBLIC_HOST for a Let's Encrypt certificate."
  value       = "${replace(aws_lightsail_static_ip.node.ip_address, ".", "-")}.sslip.io"
}
