import awkward as ak
from coffea.nanoevents.methods import vector


ak.behavior.update(vector.behavior)


def calculate_photon_inter_isolation(photons, pt_min=0.1, cone_radius=0.5, pt_normalization="on"):
    """
    Photon "inter-isolation": for every photon, the sum of the pT of the other photons of the collection
    with pT > pt_min within DeltaR < cone_radius.

    Args:
        photons (awkward.Array): photon collection (pt, eta, phi, mass).
        pt_min (float): minimum pT for a neighbouring photon to be counted.
        cone_radius (float): fixed cone size DeltaR_max.
        pt_normalization (str): "on" divides by the pT of the photon, "off" returns the sum of the pT.

    Returns:
        awkward.Array: one value per photon.
    """
    photons = ak.with_name(photons, "PtEtaPhiMLorentzVector")
    neighbours = photons[photons.pt > pt_min]

    photon, neighbour = ak.unzip(ak.cartesian([photons, neighbours], nested=True))
    delta_r = photon.delta_r(neighbour)
    sum_pt = ak.sum(neighbour.pt[(0 < delta_r) & (delta_r < cone_radius)], axis=-1)

    return sum_pt / photons.pt if pt_normalization == "on" else sum_pt
