"""V5 KNN inference for Siddha Prakriti.

Supports:
- One-image testing with automatic foreground extraction and full-forearm crop.
- Existing three-view acquisition workflow (each view is predicted independently).
The feature extractors below mirror cells 15 and 27 of the supplied V5 notebook.
"""
from pathlib import Path
import io
import math
import time

import cv2
import joblib
import numpy as np
import pandas as pd
import pywt
from PIL import Image
from rembg import remove, new_session
from skimage.feature import local_binary_pattern, graycomatrix, graycoprops

SIZE = 224
TARGETS = ["Vatham", "Pitham", "Kapham"]


def _read_image(path):
    with Image.open(path) as im:
        return im.convert("RGB")


def _largest_component(mask):
    binary = (mask > 0).astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(binary, 8)
    if count <= 1:
        raise ValueError("Background removal did not detect a forearm.")
    idx = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    return (labels == idx).astype(np.uint8) * 255


def _standardize_full_forearm(rgb, mask, size=SIZE):
    """Full foreground bounding box + 3% margin, as in notebook cell 13."""
    mask = (mask > 127).astype(np.uint8) * 255
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    ys, xs = np.where(mask > 0)
    if len(xs) < 500:
        raise ValueError("Too little foreground detected. Retake with the complete forearm visible.")
    x1, x2 = int(xs.min()), int(xs.max()) + 1
    y1, y2 = int(ys.min()), int(ys.max()) + 1
    margin = round(max(x2 - x1, y2 - y1) * 0.03)
    x1, x2 = max(0, x1-margin), min(gray.shape[1], x2+margin)
    y1, y2 = max(0, y1-margin), min(gray.shape[0], y2+margin)
    crop_gray = gray[y1:y2, x1:x2].copy()
    crop_rgb = rgb[y1:y2, x1:x2].copy()
    crop_mask = mask[y1:y2, x1:x2] > 0
    if crop_mask.mean() < 0.12:
        raise ValueError("Foreground mask is too fragmented. Use a plain contrasting background.")
    median_gray = int(np.median(gray[mask > 0]))
    median_rgb = np.median(rgb[mask > 0], axis=0).astype(np.uint8)
    crop_gray[~crop_mask] = median_gray
    crop_rgb[~crop_mask] = median_rgb
    h, w = crop_gray.shape
    scale = min(size / w, size / h)
    nw, nh = max(1, min(size, round(w*scale))), max(1, min(size, round(h*scale)))
    interp = cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR
    resized_gray = cv2.resize(crop_gray, (nw, nh), interpolation=interp)
    resized_rgb = cv2.resize(crop_rgb, (nw, nh), interpolation=interp)
    resized_mask = cv2.resize((crop_mask.astype(np.uint8)*255), (nw, nh), interpolation=cv2.INTER_NEAREST)
    output_gray = np.full((size, size), median_gray, dtype=np.uint8)
    output_rgb = np.empty((size, size, 3), dtype=np.uint8)
    output_rgb[:] = median_rgb
    output_mask = np.zeros((size, size), dtype=np.uint8)
    left, top = (size-nw)//2, (size-nh)//2
    output_gray[top:top+nh, left:left+nw] = resized_gray
    output_rgb[top:top+nh, left:left+nw] = resized_rgb
    output_mask[top:top+nh, left:left+nw] = resized_mask
    output_gray[output_mask == 0] = median_gray
    return output_rgb, output_gray, output_mask


def _original_94_features(gray, mask):
    """V5 notebook cell 15: mask-aware 94 handcrafted features."""
    g = gray.astype(np.float32)
    skin = mask > 127
    core = cv2.erode(skin.astype(np.uint8), np.ones((5, 5), np.uint8), iterations=1) > 0
    if core.sum() < 30:
        core = skin
    values = g[core].astype(np.float64)
    if values.size < 20:
        raise ValueError("Insufficient forearm skin pixels after segmentation.")
    f = {}
    def add(name, value):
        f["f_" + name] = float(value)
    mean, std = values.mean(), values.std()
    add("int_mean", mean); add("int_std", std)
    add("int_min", values.min()); add("int_max", values.max())
    for p in [10,25,50,75,90]:
        add(f"int_p{p}", np.percentile(values,p))
    add("int_skew", np.mean(((values-mean)/(std+1e-8))**3))
    hist = np.histogram(values,bins=16,range=(0,256))[0].astype(float)
    hist /= max(1,hist.sum())
    add("int_entropy", -(hist*np.log2(hist+1e-12)).sum())
    for P,R in [(8,1),(16,2)]:
        lbp = local_binary_pattern(gray,P,R,method="uniform").astype(np.int32)
        counts = np.bincount(lbp[core],minlength=P+2)[:P+2].astype(float)
        counts /= max(1,counts.sum())
        for i,v in enumerate(counts): add(f"lbp{P}_{i}",v)
    quant=(gray.astype(np.int32)//16).clip(0,15)
    matrix=np.zeros((16,16),dtype=float); H,W=gray.shape
    for dy,dx in [(0,1),(1,0),(1,1),(1,-1)]:
        y0=max(0,dy); y1=H+min(0,dy); x0=max(0,dx); x1=W+min(0,dx)
        valid=core[y0:y1,x0:x1] & core[y0-dy:y1-dy,x0-dx:x1-dx]
        a=quant[y0:y1,x0:x1][valid]; b=quant[y0-dy:y1-dy,x0-dx:x1-dx][valid]
        if len(a):
            matrix += np.bincount(a*16+b,minlength=256).reshape(16,16)
    matrix=matrix+matrix.T; matrix/=max(1,matrix.sum())
    ii,jj=np.indices((16,16)); diff=ii-jj
    add("glcm_contrast",(matrix*diff**2).sum())
    add("glcm_homogeneity",(matrix/(1+diff**2)).sum())
    asm=(matrix**2).sum(); add("glcm_asm",asm); add("glcm_energy",np.sqrt(asm))
    add("glcm_entropy",-(matrix*np.log2(matrix+1e-12)).sum())
    px,py=matrix.sum(1),matrix.sum(0); ids=np.arange(16)
    mx,my=(px*ids).sum(),(py*ids).sum()
    vx,vy=(px*(ids-mx)**2).sum(),(py*(ids-my)**2).sum()
    add("glcm_correlation",(((ii-mx)*(jj-my)*matrix).sum()/np.sqrt(vx*vy+1e-12)))
    for sigma in [2,4]:
        for j,theta in enumerate(np.linspace(0,np.pi,4,endpoint=False)):
            kernel=cv2.getGaborKernel((15,15),sigma,theta,4*sigma,0.5,0,cv2.CV_32F)
            response=cv2.filter2D(g,cv2.CV_32F,kernel); v=np.abs(response[core])
            add(f"gabor_s{sigma}_o{j}_mean",v.mean()); add(f"gabor_s{sigma}_o{j}_std",v.std())
    coeff=pywt.wavedec2(g,wavelet="db2",level=2)
    for level,bands in [("L2",coeff[1]),("L1",coeff[2])]:
        for direction,band in zip(["H","V","D"],bands):
            bm=cv2.resize(core.astype(np.uint8),(band.shape[1],band.shape[0]),interpolation=cv2.INTER_NEAREST)>0
            v=np.abs(band[bm]).astype(float)
            if v.size==0: v=np.zeros(1)
            add(f"wavelet_{level}_{direction}_std",v.std())
            add(f"wavelet_{level}_{direction}_energy",np.mean(v**2))
            energy=v**2; p=energy/(energy.sum()+1e-12)
            add(f"wavelet_{level}_{direction}_entropy",-(p*np.log2(p+1e-12)).sum())
    gx=cv2.Sobel(g,cv2.CV_32F,1,0,ksize=3); gy=cv2.Sobel(g,cv2.CV_32F,0,1,ksize=3)
    magnitude=cv2.magnitude(gx,gy); orientation=np.mod(np.arctan2(gy,gx),np.pi)
    oh=np.histogram(orientation[core],bins=9,range=(0,np.pi),weights=magnitude[core])[0].astype(float)
    oh/=max(1e-12,oh.sum())
    for i,v in enumerate(oh): add(f"gradient_bin_{i}",v)
    add("gradient_mean",magnitude[core].mean()); add("gradient_std",magnitude[core].std())
    edges=cv2.Canny(gray,80,160)>0; add("edge_density",edges[core].mean())
    window=np.outer(np.hanning(g.shape[0]),np.hanning(g.shape[1]))
    spectrum=np.fft.fftshift(np.fft.fft2((g-mean)*window)); power=np.abs(spectrum)**2
    fy=np.fft.fftshift(np.fft.fftfreq(g.shape[0])); fx=np.fft.fftshift(np.fft.fftfreq(g.shape[1]))
    radius=np.sqrt(fy[:,None]**2+fx[None,:]**2); total=power.sum()+1e-12
    add("fft_low",power[radius<0.08].sum()/total)
    add("fft_mid",power[(radius>=0.08)&(radius<0.22)].sum()/total)
    add("fft_high",power[radius>=0.22].sum()/total)
    return f


def _extract_skin_patches(gray, mask):
    skin=(mask>127).astype(np.uint8)
    inner=cv2.erode(skin,np.ones((5,5),np.uint8),iterations=1)
    h,w=gray.shape; patches=[]
    for y in range(0,h-24+1,12):
        for x in range(0,w-24+1,12):
            pm=inner[y:y+24,x:x+24]
            if float(pm.mean())>=0.98:
                patches.append(gray[y:y+24,x:x+24].copy())
    if len(patches)>30:
        ids=np.linspace(0,len(patches)-1,30,dtype=int)
        patches=[patches[i] for i in ids]
    return patches


def _patch_feature_row(patch):
    image=patch.astype(np.float32); mean,std=image.mean(),image.std()
    normalized=np.clip((image-mean)/(std+1e-6)*32+128,0,255).astype(np.uint8)
    f={}
    for P,R in [(8,1),(16,2)]:
        lbp=local_binary_pattern(normalized,P,R,method="uniform")
        interior=lbp[2:-2,2:-2]
        counts=np.bincount(interior.astype(int).ravel(),minlength=P+2)[:P+2].astype(float)
        counts/=max(counts.sum(),1)
        for i,v in enumerate(counts): f[f"lbp{P}_{i}"]=float(v)
    quant=(normalized//16).astype(np.uint8)
    glcm=graycomatrix(quant,distances=[1],angles=[0,np.pi/4,np.pi/2,3*np.pi/4],levels=16,symmetric=True,normed=True)
    for name in ["contrast","homogeneity","energy","correlation"]:
        f[f"glcm_{name}"]=float(graycoprops(glcm,name).mean())
    gx=cv2.Sobel(normalized,cv2.CV_32F,1,0,ksize=3); gy=cv2.Sobel(normalized,cv2.CV_32F,0,1,ksize=3)
    mag=cv2.magnitude(gx,gy)
    f["gradient_mean"]=float(mag[2:-2,2:-2].mean()); f["gradient_std"]=float(mag[2:-2,2:-2].std())
    hist=np.histogram(normalized,bins=16,range=(0,256))[0].astype(float); p=hist/max(hist.sum(),1)
    f["local_entropy"]=float(-(p*np.log2(p+1e-12)).sum())
    return f


def _patch_features(gray, mask):
    patches=_extract_skin_patches(gray,mask)
    if not patches:
        raise ValueError("No fully covered 24x24 skin patches found. Use a larger, clearer forearm image.")
    frame=pd.DataFrame([_patch_feature_row(p) for p in patches])
    means=frame.mean(); stds=frame.std(ddof=0)
    out={}
    for col in frame.columns:
        out[f"patch_{col}_mean"]=float(means[col])
        out[f"patch_{col}_std"]=float(stds[col])
    return out, len(patches)


class PrakritiPredictor:
    def __init__(self, model_dir: Path, output_dir: Path):
        self.model_dir=Path(model_dir); self.output_dir=Path(output_dir)
        self.bundle=None; self.models={}; self.configs={}; self.rembg_session=None

    def load(self):
        model_path=self.model_dir/"siddha_prakriti_knn_v5.joblib"
        if not model_path.exists():
            raise FileNotFoundError(f"Missing {model_path.name} in {self.model_dir}")
        self.bundle=joblib.load(model_path)
        if self.bundle.get("version")!="V5_Final_KNN":
            raise ValueError("The loaded model is not V5_Final_KNN.")
        self.models=self.bundle["models"]
        self.configs=self.bundle["configurations"]
        for label in TARGETS:
            if label not in self.models or label not in self.configs:
                raise ValueError(f"Model bundle is missing {label}.")
            expected=len(self.configs[label]["feature_columns"])
            actual=int(self.models[label].n_features_in_)
            if expected!=actual:
                raise ValueError(f"{label}: config expects {expected} features but model expects {actual}.")
        self.rembg_session=new_session("u2net")

    def _foreground(self, path):
        original=_read_image(path)
        rgba=original.convert("RGBA")
        result=remove(rgba,session=self.rembg_session)
        if isinstance(result,bytes):
            from PIL import Image as PILImage
            result=PILImage.open(io.BytesIO(result)).convert("RGBA")
        else:
            result=result.convert("RGBA")
        alpha=np.asarray(result.getchannel("A"))
        mask=(alpha>10).astype(np.uint8)*255
        mask=_largest_component(mask)
        rgb=np.asarray(original).copy()
        # Preserve source pixels, use alpha only as the segmentation mask.
        full, full_gray, full_mask=_standardize_full_forearm(rgb,mask)
        fg=Image.fromarray(full); m=Image.fromarray(full_mask)
        stem=Path(path).stem
        self.output_dir.mkdir(parents=True,exist_ok=True)
        fg.save(self.output_dir/f"{stem}_foreground.png")
        m.save(self.output_dir/f"{stem}_rembg_mask.png")
        overlay=np.asarray(original).copy()
        overlay[mask>0]=(overlay[mask>0]*0.68+np.array([40,190,120])*0.32).astype(np.uint8)
        contours,_=cv2.findContours(mask,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
        cv2.drawContours(overlay,contours,-1,(30,220,100),max(2,overlay.shape[1]//500))
        Image.fromarray(overlay).save(self.output_dir/f"{stem}_outline.png")
        return fg,m,full_gray

    def predict(self, path):
        started=time.time()
        fg,mask_img,gray=self._foreground(path)
        seg_time=time.time()-started
        mask=np.asarray(mask_img.convert("L"))
        original_features=_original_94_features(gray,mask)
        patch_features,patch_count=_patch_features(gray,mask)
        all_features={**original_features,**patch_features}
        rows=[]
        for label in TARGETS:
            cfg=self.configs[label]
            cols=cfg["feature_columns"]
            missing=[c for c in cols if c not in all_features]
            if missing:
                raise ValueError(f"{label}: missing {len(missing)} model features: {missing[:8]}")
            x=pd.DataFrame([[all_features[c] for c in cols]],columns=cols,dtype=float)
            model=self.models[label]
            probability=float(model.predict_proba(x)[0,list(model.classes_).index(1)])
            threshold=float(cfg.get("threshold",0.5))
            present=probability>=threshold
            rows.append({
                "dosha":label,
                "threshold_percent":round(threshold*100,2),
                "prediction":"Present" if present else "Absent",
                "probability":round(probability*100,1),
                "internal_probability":round(probability*100,2),
                "model_details":[cfg.get("feature_set","V5 KNN"),f"KNN k={cfg.get('neighbors')} {cfg.get('distance')}"]
            })
        stem=Path(path).stem
        return {
            "timings":{"segmentation_s":round(seg_time,2),"features_and_prediction_s":round(time.time()-started-seg_time,2)},
            "image_name":Path(path).name,
            "predictions":rows,
            "foreground_url":f"/api/processed/foreground/{stem}",
            "mask_url":f"/api/processed/mask/{stem}",
            "outline_url":f"/api/processed/outline/{stem}",
            "feature_count":{"Vatham":70,"Pitham":164,"Kapham":70},
            "patch_count":patch_count,
            "note":"Research prototype output; not a medical diagnosis. Probability is a classifier score, not percentage body constitution."
        }
