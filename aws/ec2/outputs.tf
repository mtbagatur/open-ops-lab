output "public_ip" {
  value = aws_eip.host.public_ip
}

output "ssh_command" {
  value = "ssh ubuntu@${aws_eip.host.public_ip}"
}

output "grafana_tunnel" {
  description = "Admin access before (and besides) the public hostname."
  value       = "ssh -L 3000:127.0.0.1:30300 ubuntu@${aws_eip.host.public_ip}"
}
