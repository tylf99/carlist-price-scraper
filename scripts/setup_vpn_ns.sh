#!/bin/bash
NS_NAME="vpn_scraper"
OVPN_PATH="/root/carlist-scraper/vpn/surfshark.ovpn"
PASS_PATH="/root/carlist-scraper/vpn/pass.txt"

# Ensure we are root
if [[ $EUID -ne 0 ]]; then
   echo "This script must be run as root"
   exit 1
fi

# Clean up existing namespace
ip netns del $NS_NAME 2>/dev/null
killall openvpn 2>/dev/null

# Create namespace
ip netns add $NS_NAME
ip netns exec $NS_NAME ip link set lo up

# Create veth pair for namespace internet access
ip link add veth_host type veth peer name veth_ns
ip link set veth_ns netns $NS_NAME

# Setup host side
ip addr add 10.200.1.1/24 dev veth_host
ip link set veth_host up

# Setup namespace side
ip netns exec $NS_NAME ip addr add 10.200.1.2/24 dev veth_ns
ip netns exec $NS_NAME ip link set veth_ns up
ip netns exec $NS_NAME ip route add default via 10.200.1.1

# Enable NAT on host
sysctl -w net.ipv4.ip_forward=1
iptables -t nat -A POSTROUTING -s 10.200.1.0/24 -o eth0 -j MASQUERADE

# Start OpenVPN inside namespace
ip netns exec $NS_NAME openvpn --config $OVPN_PATH --auth-user-pass $PASS_PATH --dev tun0 --daemon

# Wait for tun0 to come up
echo "Waiting for VPN to connect..."
for i in {1..20}; do
    if ip netns exec $NS_NAME ip addr show dev tun0 &>/dev/null; then
        echo "VPN connected!"
        break
    fi
    sleep 1
done

# Set DNS inside the namespace
mkdir -p /etc/netns/$NS_NAME
echo "nameserver 8.8.8.8" > /etc/netns/$NS_NAME/resolv.conf
echo "nameserver 1.1.1.1" >> /etc/netns/$NS_NAME/resolv.conf

echo "Namespace $NS_NAME is ready."
