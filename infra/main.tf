resource "aws_lightsail_instance" "node" {
  name              = var.instance_name
  availability_zone = var.availability_zone
  blueprint_id      = var.blueprint_id
  bundle_id         = var.bundle_id
  key_pair_name     = var.key_pair_name
  ip_address_type   = "ipv4"
  user_data         = replace(file("${path.module}/bootstrap.sh"), "\r\n", "\n")
}

resource "aws_lightsail_static_ip" "node" {
  name = "${var.instance_name}-ip"
}

resource "aws_lightsail_static_ip_attachment" "node" {
  static_ip_name = aws_lightsail_static_ip.node.id
  instance_name  = aws_lightsail_instance.node.id
}

resource "aws_lightsail_instance_public_ports" "node" {
  instance_name = aws_lightsail_instance.node.name

  port_info {
    protocol  = "tcp"
    from_port = 22
    to_port   = 22
    cidrs     = var.ssh_allowed_cidrs
  }

  port_info {
    protocol  = "tcp"
    from_port = 80
    to_port   = 80
    cidrs     = ["0.0.0.0/0"]
  }

  port_info {
    protocol  = "tcp"
    from_port = 443
    to_port   = 443
    cidrs     = ["0.0.0.0/0"]
  }
}
