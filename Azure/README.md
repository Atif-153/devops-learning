# Secure VNet with Public & Private Subnets (Azure)

## Overview

In this project I built a small, secure network in Microsoft Azure: a Virtual Network with a public and a private subnet, one Linux VM in each, and tightly controlled inbound and outbound traffic. Neither VM has its own public IP. The public VM is reached through a load balancer. The private VM can only be reached through Azure Bastion, and it gets to the internet through a NAT Gateway. Azure Monitor alerts email me when a VM is under pressure.

## Architecture
![Network topology](images/Assignment-1.gif)




## Components

### Virtual Network and subnets
| Subnet | Range | Purpose |
|--------|-------|---------|
| Public | `10.0.1.0/24` | `app-01`, reachable from my IP |
| Private | `10.0.2.0/24` | `app-02`, no inbound from the internet, default outbound disabled |
| AzureBastionSubnet | `10.0.3.0/26` | Azure Bastion (Azure requires this exact name and at least a /26) |

**How it works:** Azure adds system routes to every subnet automatically, including `0.0.0.0/0` with next hop `Internet`, so there is no gateway or route table to build for basic internet access. I checked these under the NIC's **Effective routes**. Running `ip route` inside the VM only shows the guest's own gateway, not Azure's routing.

**Why:** Separating public and private workloads lets me apply different rules to each tier and keep the private VM off the internet.

### Standard Load Balancer (inbound to the public VM)
A public frontend IP, a backend pool containing `app-01`, and an **inbound NAT rule** forwarding port 22 to the VM.

**How it works:** The Standard LB is pass-through, not a proxy. The VM sees the real client IP (I confirmed this with `who`), so the VM's NSG has to allow my home IP, not the LB's.

**Why:** It keeps the public IP off the VM itself. The VM is only exposed on the port I chose to forward, and the setup can grow into proper load balancing later.

### NAT Gateway (outbound for the private subnet)
A NAT Gateway with a static public IP, associated with the private subnet.

**How it works:** It's outbound-only SNAT. It attaches to the subnet directly rather than through a route, and it allows no inbound connections. Every outbound connection from `app-02` leaves from the NAT Gateway's public IP.

**Why:** The private VM still needs outbound access for updates and packages, but through a known, static IP that I control, and with no way in from the internet.

### Default outbound access (public VM)
The load balancer only has an inbound NAT rule. It has no load-balancing rule and no outbound rule, and the public subnet doesn't have default outbound disabled. So `app-01` reaches the internet through Azure's **default outbound access**: an implicit, Microsoft-owned IP that isn't static and that I don't control.

Azure picks outbound in this order: **NAT Gateway > instance public IP > LB outbound rule > default outbound access**. Microsoft is retiring default outbound access. It also goes against zero trust, because a VM can reach the internet without anyone deciding it should, which is a data exfiltration and command-and-control risk. In production I would disable it and send the public subnet through a NAT Gateway too.

### Network Security Groups
NSGs are attached to each VM's NIC.

**app-01:** `Home-SSH` allows TCP 22 from the internet only from my home IP. Bastion reaches it through Azure's default `AllowVnetInBound` rule.

**app-02:**
| Priority | Name | Rule |
|----------|------|------|
| 100 | Home-SSH | Allow 22 from my IP |
| 101 | bastion | Allow TCP 22/3389 from `10.0.3.0/26` |
| 120 | Deny-All-vnet | Deny inbound from `VirtualNetwork` |

**How it works:** Rules are checked by priority, lowest number first, and the first match wins. Azure's default `AllowVnetInBound` rule (65000) would let anything in the VNet reach `app-02`, so `Deny-All-vnet` overrides it. Only Bastion gets through.

**Why:** Least privilege. Each VM accepts only the traffic it needs, from the sources that need it.

![NSG rules](images/nsg-rules.png)

### Azure Bastion
**How it works:** I connect to Bastion over HTTPS (443) in the Azure portal, and Bastion opens SSH to the VM over its private IP.

**Why:** Admin access to the private VM with no public IP and no SSH port open to the internet. It's a managed service, so there's no jump box to patch.

### Monitoring and alerting
VM platform metrics flow to **Azure Monitor**. **Alert rules** scoped to the resource group watch every VM in it, and an **Action Group** sends me an email.

- `Percentage CPU` > 80% (average)
- Low `Available Memory Bytes`

**Why:** A resource-group scope means a new VM is covered automatically. Email is enough for a project this size.

Alert Rules
![Alert rules](images/alert-rules.png)
Alert Email
![Alert email](images/alert-email.png)

## Testing

| Test | How | Result |
|------|-----|--------|
| SSH to the public VM | `ssh` to the LB frontend IP | ✅ Connected |
| Inbound locked to my IP | Removed `Home-SSH` and retried | ✅ Connection timed out |
| LB is pass-through | `who` on `app-01` | ✅ Showed my home IP |
| Private VM outbound | `ping google.com`, `curl google.com` from `app-02` | ✅ Works through the NAT Gateway |
| Public VM outbound | `curl ifconfig.me` from `app-01` | ✅ Returned a default outbound IP, not one of mine |
| Bastion access | Connected to `app-02` through Bastion | ✅ Connected |
| NSG logic | Network Watcher **IP flow verify** | ✅ Allowed by the `bastion` rule |
| Alerting | Memory alert on a 1 GB VM | ✅ Fired and emailed me |

## Problems & Fixes

1. **Unsure whether the NSG should allow my IP or the LB's.** I removed the SSH rule and checked `who`, which proved the LB passes the client IP through.
2. **Bastion wouldn't connect.** I had added Bastion's documented rules (443 from `GatewayManager`, etc.) to the VM's NSG. Those rules belong on an NSG on `AzureBastionSubnet`. The VM only needs 22 from the Bastion subnet. IP flow verify showed my rule was fine, and the real cause was the wrong username for that VM.
3. **Unknown outbound IP on the public VM.** `curl ifconfig.me` returned an IP I didn't own. That was default outbound access, which taught me the outbound precedence above.
4. **Memory alert fired straight away.** A 1 GB VM sits close to any fixed memory threshold, so thresholds need tuning per VM size.

## What I Learned

- **Routing:** Azure system routes and effective routes, and why the guest OS doesn't show the full picture.
- **Outbound:** The outbound precedence order, why implicit default outbound is a security risk, and why explicit outbound through a NAT Gateway is better. **Public IP prefixes** give a contiguous block of IPs, which makes allowlisting easier and adds about 64k SNAT ports per IP to avoid SNAT port exhaustion.
- **NSGs:** Default rules like `AllowVnetInBound` are permissive, so "internal only" needs an explicit deny. Rules for a service subnet (Bastion) are different from rules on the target VM.
- **Troubleshooting:** Prove things with `who`, Effective routes and IP flow verify instead of guessing.
- **Monitoring:** Check frequency vs lookback window. Platform metrics can't see inside the OS (disk free space needs the Azure Monitor Agent / VM Insights). Badly tuned thresholds lead to alert fatigue.

## Takeaways

The build was simple. The value was in understanding *why* each component behaves as it does: pass-through load balancing, subnet-attached NAT, implicit outbound and permissive default rules.
