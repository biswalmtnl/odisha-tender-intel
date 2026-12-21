"""Public-source catalogue and query builder for Odisha telecom tender discovery."""
from itertools import product

PORTALS = {
    "Odisha eProcurement": "tendersodisha.gov.in",
    "Odisha Government": "odisha.gov.in",
    "CPPP": "eprocure.gov.in",
    "GeM": "gem.gov.in",
    "Central eTender": "etenders.gov.in",
}
ORG_SEEDS = {
    "Orissa High Court": "orissahighcourt.nic.in",
    "AIIMS Bhubaneswar": "aiimsbhubaneswar.nic.in",
    "IIT Bhubaneswar": "iitbbs.ac.in",
    "NIT Rourkela": "nitrkl.ac.in",
    "NISER": "niser.ac.in",
    "IIM Sambalpur": "iimsambalpur.ac.in",
    "Utkal University": "utkaluniversity.ac.in",
    "Ravenshaw University": "ravenshawuniversity.ac.in",
    "Sambalpur University": "suniv.ac.in",
    "Berhampur University": "buodisha.edu.in",
    "OUAT": "ouat.ac.in",
    "VSSUT": "vssut.ac.in",
    "BPUT": "bput.ac.in",
    "OUTR": "outr.ac.in",
    "SCB Medical College": "scbmch.nic.in",
    "OCAC": "ocac.in",
    "Odisha Electronics and IT": "it.odisha.gov.in",
    "OPTCL": "optcl.co.in",
    "GRIDCO": "gridco.co.in",
    "TPCODL": "tpcentralodisha.com",
    "TPNODL": "tpnorthernodisha.com",
    "TPWODL": "tpwesternodisha.com",
    "TPSODL": "tpsouthernodisha.com",
    "IDCO": "idco.in",
    "WATCO": "watcoodisha.nic.in",
    "BDA": "bdabbsr.in",
    "BSCL": "smartcitybhubaneswar.gov.in",
    "POWERGRID": "powergrid.in",
    "NALCO": "nalcoindia.com",
    "IOCL": "iocl.com",
    "NTPC": "ntpc.co.in",
    "Mahanadi Coalfields": "mahanadicoal.in",
    "SAIL": "sail.co.in",
    "Paradip Port Authority": "paradipport.gov.in",
    "East Coast Railway": "eastcoastrail.indianrailways.gov.in",
    "DRDO": "drdo.gov.in",
    "Central University of Odisha": "cuo.ac.in",
    "STPI Bhubaneswar": "bhubaneswar.stpi.in",
}
SERVICE_TERMS = [
    '"internet leased line"', '"leased internet"', '"dedicated internet"',
    '"internet bandwidth"', '"bandwidth connectivity"', '"internet connectivity"',
    '"ISP service"', '"internet service provider"', '"managed internet"',
    '"MPLS"', '"SD-WAN"', '"WAN connectivity"', '"VPN connectivity"',
    '"OFC"', '"optical fibre"', '"optical fiber"', '"OPGW"', '"dark fibre"',
    '"fiber cable"', '"fibre cable"', '"duct"', '"telecommunication"',
    '"telecom network"', '"network connectivity"', '"LAN"', '"Wi-Fi"',
    '"wireless network"', '"router"', '"switch"', '"SIP trunk"', '"PRI line"',
    '"VoIP"', '"EPABX"', '"VSAT"', '"data centre connectivity"',
    '"DC DR connectivity"', '"NOC"', '"network AMC"', '"telecom AMC"',
]
ODISHA_LOCATIONS = [
    "Odisha", "Bhubaneswar", "Cuttack", "Rourkela", "Sambalpur",
    "Berhampur", "Jajpur", "Paradip", "Talcher", "Angul", "Jharsuguda",
    "Balasore", "Koraput", "Puri", "Khurda", "Rayagada", "Keonjhar",
    "Dhenkanal", "Baripada", "Bhadrak", "Sundargarh", "Kalahandi",
]

def build_queries():
    queries = []
    for domain in PORTALS.values():
        for term in SERVICE_TERMS:
            queries.append(f"site:{domain} {term} Odisha tender")
        queries.append(f"site:{domain} Odisha telecom internet bandwidth active bid tender")
    for organisation, domain in ORG_SEEDS.items():
        for term in SERVICE_TERMS:
            queries.append(f"site:{domain} {term} tender Odisha")
        queries.append(f"site:{domain} {organisation} tender procurement network internet")
    for term, location in product(SERVICE_TERMS, ODISHA_LOCATIONS):
        queries.append(f"{term} {location} tender RFP bid")
    queries.extend([
        "Odisha government tender internet leased line ISP bandwidth MPLS",
        "Odisha district court internet leased line SD-WAN tender",
        "Odisha university institute college internet connectivity tender",
        "Odisha central PSU tender telecom OFC OPGW network connectivity",
        "Odisha GeM bid internet bandwidth leased line telecom service",
        "Odisha CPPP tender ISP internet connectivity networking",
        "Odisha eprocurement tender optical fibre telecom network",
        "Odisha government data centre disaster recovery connectivity tender",
        "Odisha tender router switch firewall LAN Wi-Fi AMC",
        "Odisha telecom tender corrigendum extension cancellation bandwidth",
    ])
    return list(dict.fromkeys(queries))
