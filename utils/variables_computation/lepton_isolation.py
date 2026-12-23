import awkward as ak
import numpy as np
from coffea.nanoevents.methods import vector


ak.behavior.update(vector.behavior)


def mini_isolation_cone(lepton_pt, kt_scale=10.0, mindr=0.05, maxdr=0.2):
    return np.minimum(np.maximum(kt_scale / lepton_pt, mindr), maxdr)


def calculate_leptons_mini_isolation(
        leptons,
        pf_cands,
        mindr=0.05,
        maxdr=0.2,
        kt_scale=10.0,
        ptthresh=0.5,
        deadcone_ch=0.0001,
        deadcone_ph=0.01,
        deadcone_nh=0.01,
    ):
    """
    Implementation of MiniIsolation for Run3 Scouting following
    https://github.com/cms-sw/cmssw/blob/0cbc4b00b1664496105480e9f561a29ba7c9a68b/PhysicsTools/PatUtils/interface/MiniIsolation.h
    without pileup correction term.
    """
    lepton, cand = ak.unzip(ak.cartesian([leptons, pf_cands], axis=1, nested=True))
    delta_r = lepton.delta_r(cand)
    in_cone = delta_r <= mini_isolation_cone(lepton.pt, kt_scale, mindr, maxdr)

    pdg_id = abs(cand.pdgId)
    from_pv = cand.vertex == 0
    charged = in_cone & (pdg_id == 211) & from_pv & (delta_r > deadcone_ch)
    neutral_hadrons = in_cone & (pdg_id == 130) & (cand.pt > ptthresh) & (delta_r > deadcone_nh)
    photons = in_cone & (pdg_id == 22) & (cand.pt > ptthresh) & (delta_r > deadcone_ph)
    
    sum_pt = lambda mask: ak.sum(ak.where(mask, cand.pt, 0.), axis=-1)
    return (sum_pt(charged) + np.maximum(0., sum_pt(neutral_hadrons) + sum_pt(photons))) / leptons.pt
