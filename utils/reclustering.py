"""
Recluster jets from PF candidates with fastjet, and recompute from the constituents the jet variables that the
ntuple stores (multiplicities and energy fractions).
"""
import awkward as ak
import fastjet
import numpy as np


# Jet area settings of the CMSSW jet producers (ak4PFJets defaults, cloned for the scouting AK4/AK8 NanoAOD jets):
# Ghost_EtaMax = 5.0, Active_Area_Repeats = 1, GhostArea = 0.01, active area (ghosts not kept as constituents).
GHOST_ETA_MAX = 5.0
GHOST_AREA = 0.01
GHOST_REPEATS = 1


def recluster(pt, eta, phi, mass, radius=0.8, pt_min=170.0, algorithm=fastjet.antikt_algorithm,
              ghost_eta_max=GHOST_ETA_MAX, ghost_area=GHOST_AREA, ghost_repeats=GHOST_REPEATS):
    """Recluster the PF candidates event by event with FastJet's ClusterSequenceArea (as CMSSW does).

    Returns, with one entry per input event:
      jets      record array with pt, eta, phi, mass, area, sorted by decreasing pt
      cand_idx  index of each constituent in the event's PF candidate list (one entry per (jet, constituent) pair)
      jet_idx   index of the jet that constituent belongs to (same layout as cand_idx)
    Uses the classic PseudoJet interface rather than the awkward multi-event one; it is the only one that
    provides jet areas, and it avoids the awkward-1 code path of the fastjet bindings.
    """
    counts = np.asarray(ak.num(pt, axis=1), dtype=np.int64)
    n_events = len(counts)

    def flat(x):
        return np.asarray(ak.to_numpy(ak.flatten(x)), dtype=np.float64)

    f_pt, f_eta, f_phi, f_mass = flat(pt), flat(eta), flat(phi), flat(mass)
    f_px, f_py, f_pz = f_pt * np.cos(f_phi), f_pt * np.sin(f_phi), f_pt * np.sinh(f_eta)
    f_e = np.sqrt(f_px**2 + f_py**2 + f_pz**2 + f_mass**2)

    jet_def = fastjet.JetDefinition(algorithm, radius)
    area_def = fastjet.AreaDefinition(fastjet.active_area,
                                      fastjet.GhostedAreaSpec(ghost_eta_max, ghost_repeats, ghost_area))

    jet_vars = {k: [] for k in ("pt", "eta", "phi", "mass", "area")}
    n_jets = np.zeros(n_events, dtype=np.int64)
    pair_cand, pair_jet = [], []
    n_pairs = np.zeros(n_events, dtype=np.int64)

    start = 0
    for i_event, n_cands in enumerate(counts):
        if n_cands == 0:
            continue
        particles = []
        for i in range(n_cands):
            k = start + i
            p = fastjet.PseudoJet(f_px[k], f_py[k], f_pz[k], f_e[k])
            p.set_user_index(i)
            particles.append(p)
        start += n_cands

        cluster_sequence = fastjet.ClusterSequenceArea(particles, jet_def, area_def)
        jets = fastjet.sorted_by_pt(cluster_sequence.inclusive_jets(pt_min))
        n_jets[i_event] = len(jets)

        for i_jet, jet in enumerate(jets):
            jet_vars["pt"].append(jet.pt())
            jet_vars["eta"].append(jet.eta())
            jet_vars["phi"].append(jet.phi_std())
            jet_vars["mass"].append(np.sqrt(max(jet.m2(), 0.0)))
            jet_vars["area"].append(jet.area())
            constituents = sorted(c.user_index() for c in jet.constituents() if c.user_index() >= 0)
            pair_cand.extend(constituents)
            pair_jet.extend([i_jet] * len(constituents))
            n_pairs[i_event] += len(constituents)

    jets = ak.unflatten(
        ak.zip({k: np.asarray(v, dtype=np.float64) for k, v in jet_vars.items()}),
        n_jets,
    )
    cand_idx = ak.unflatten(np.asarray(pair_cand, dtype=np.int64), n_pairs)
    jet_idx = ak.unflatten(np.asarray(pair_jet, dtype=np.int64), n_pairs)

    return jets, cand_idx, jet_idx


def jet_constituent_features(cand_pt, cand_eta, cand_mass, cand_pdg, cand_idx, jet_idx, n_jets):
    """Multiplicities and energy fractions of the jets, recomputed from their constituents.
    """
    # energy and pdgid  of every constituent, one entry per (jet, constituent) pair
    energy = np.sqrt((cand_pt[cand_idx] * np.cosh(cand_eta[cand_idx])) ** 2 + cand_mass[cand_idx] ** 2)
    pdg = abs(cand_pdg[cand_idx])

    # in_jet[event][pair][jet] is True if that constituent belongs to that jet
    jet_number = ak.local_index(ak.unflatten(np.zeros(int(ak.sum(n_jets))), n_jets))     # 0, 1, 2... for the jets of every event
    in_jet = jet_idx[:, :, None] == jet_number[:, None, :]

    def of_type(*types):
        mask = pdg == types[0]
        for pdg_id in types[1:]:
            mask = mask | (pdg == pdg_id)
        return mask

    def count(*types):
        return ak.sum(in_jet & of_type(*types)[:, :, None], axis=1)

    jet_energy = ak.sum(in_jet * energy[:, :, None], axis=1)

    def fraction(*types):
        return ak.sum(in_jet * (energy * of_type(*types))[:, :, None], axis=1) / jet_energy

    return {
        "nConstituents": ak.sum(in_jet, axis=1),
        "nCh": count(211), "nNh": count(130), "nPhotons": count(22), "nElectrons": count(11), "nMuons": count(13),
        "chHEF": fraction(211), "neHEF": fraction(130, 1), "neEmEF": fraction(22, 2),
        "chEmEF": fraction(11), "muEF": fraction(13), "hfHEF": fraction(1), "hfEmEF": fraction(2),
    }



def reclustered_jets_name(pt_min=50.0):
    """Name of the collection of the reclustered jets"""
    return f"ScoutingFatPFJetReclusteredTh{int(pt_min)}GeV"


def add_jet_reclustering_branches(events, radius=0.8, pt_min=50.0):
    """Recluster the AK8 jets from the ScoutingPFCandidates collection

    Writes a new collection: reclustered_jets_name(pt_min), with pt, eta, phi, mass and the multiplicities
    and energy fractions recomputed from the constituents, and its PF candidate matching table.
    """

    name = reclustered_jets_name(pt_min) #new collection name
    candidates = {var: events[f"ScoutingPFCandidate_{var}"] for var in ("pt", "eta", "phi", "mass", "pdgId")}

    #reclustered jets calculation
    jets, cand_idx, jet_idx = recluster(candidates["pt"], candidates["eta"], candidates["phi"], candidates["mass"],
                                        radius=radius, pt_min=pt_min)

    for var in ("pt", "eta", "phi", "mass", "area"):
        events[f"{name}_{var}"] = jets[var]

    #adding new jet matching tables
    events[f"{name}PFCands_jetIdx"] = jet_idx
    events[f"{name}PFCands_pFCandsIdx"] = cand_idx

    # adding jet multiplicities and energy fractions
    features = jet_constituent_features(candidates["pt"], candidates["eta"], candidates["mass"], candidates["pdgId"],
                                        cand_idx, jet_idx, ak.num(jets.pt))
    for var, values in features.items():
        events[f"{name}_{var}"] = values


    return events