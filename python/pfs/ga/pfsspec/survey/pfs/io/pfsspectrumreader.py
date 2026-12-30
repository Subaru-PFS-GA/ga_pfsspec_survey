import os
import sys
import numpy as np
from datetime import datetime
import pytz
from types import SimpleNamespace

import astropy.units as u

from pfs.ga.pfsspec.core import Astro, Physics
from pfs.ga.pfsspec.core.obsmod.resampling import Binning
from pfs.ga.pfsspec.core.io import SpectrumReader

from ..datamodel import *
from ..utils import *

from ..setup_logger import logger

class PfsSpectrumReader(SpectrumReader):
    def __init__(self, wave_lim=None, orig=None):
        super().__init__(wave_lim=wave_lim, orig=orig)

        if not isinstance(orig, PfsSpectrumReader):
            pass
        else:
            pass

    def add_args(self, parser):
        super().add_args(parser)

    def init_from_args(self, args):
        super().init_from_args(args)

    def is_available(self, data, arm=None, objid=None, fiberid=None, index=None):
        """
        Verify if the requested arm is available, at least according to the metadata.
        """

        def get_type_string():
            return f'{type(data).__name__}'

        def get_id_string():
            id = ''

            if isinstance(data, PfsFiberArray):
                raise NotImplementedError()
            
            if isinstance(data, PfsFiberArraySet):
                raise NotImplementedError()
            
            if isinstance(data, PfsConfig):
                id = f'pfsDesignId={data.pfsDesignId:016x}, '

            if isinstance(data, PfsConfig):
                id += f'visit={data.visit:06d}, '
            
            if objid is not None:
                id += f'objId={objid:016x}, '

            if fiberid is not None:
                id += f'fiberId={fiberid:03d}, '

            return id

        if isinstance(data, PfsFiberArray):                         # pfsSingle
            if arm is not None and arm not in data.observations.arm[0]:
                logger.warning(f'Arm {arm} not available in {get_type_string()} object.')
                return False
            
            if fiberid is not None and fiberid != data.observations.fiberId[0]:
                logger.warning(f'Fiber ID {fiberid} does not match the fiber ID {data.observations.fiberId[0]} in the {get_type_string()} object.')
                return False

            if index is not None:
                logger.warning(f'The {get_type_string()} object does not support accessign spectra by index, yet the index value of {index} is specified.')
                return False
        elif isinstance(data, PfsFiberArraySet):                    # PfsMerged, PfsArm, PfsCalibrated
            if arm is not None and arm not in data.identity.arm:
                logger.warning(f'Arm {arm} not available in {get_type_string()} object.')
                return False

            if fiberid is not None and fiberid not in data.fiberId:
                logger.warning(f'Fiber ID {fiberid} not available in {get_type_string()} object.')
                return False
            
            if index is not None and index >= len(data.fiberId):
                logger.warning(f'Index {index} out of range in {get_type_string()} object.')
                return False
        elif isinstance(data, PfsTargetSpectra):
            found = False
            for target in data.keys():
                if (objid is None or target.identity['objId'] == objid) \
                    and (arm is None or arm in data[target].observations.arm[0]):
                    
                    found = True
                    break
            
            if not found:
                logger.warning(f'Arm {arm} or objId {objid} not available in {get_type_string()} object.')
                return False
        elif isinstance(data, PfsConfig):
            if arm is not None and arm not in data.arms:
                logger.warning(f'Arm {arm} not available in {get_type_string()} object with {get_id_string()}.')
                return False

            if objid is not None and objid not in data.objId:
                logger.warning(f'Object {objid} not available in {get_type_string()} object with {get_id_string()}.')
                return False

            if fiberid is not None and fiberid not in data.fiberId:
                logger.warning(f'Fiber {fiberid} not available in {get_type_string()} object with {get_id_string()}.')
                return False
            
            if index is not None and index >= len(data.fiberId):
                logger.warning(f'Index {index} out of range in {get_type_string()} object with {get_id_string()}.')
                return False
        else:
            raise NotImplementedError()
        
        return True

    def read(self):
        raise NotImplementedError()

    def read_all(self):
        return [self.read(),]
    
    def read_from_product(self, data, spec, **kwargs):
        
        if isinstance(data, PfsFiberArray):
            self.read_from_pfsFiberArray(data, spec, **kwargs)
        elif isinstance(data, PfsFiberArraySet):
            self.read_from_pfsFiberArraySet(data, spec, **kwargs)
        elif isinstance(data, PfsTargetSpectra):
            self.read_from_pfsTargetSpectra(data, spec, **kwargs)
        else:
            raise NotImplementedError()

        return spec
    
    def read_from_pfsFiberArray(self, data, spec, arm=None,
                                wave_limits=None, wave_mask=None):
        """
        Read a spectrum from a PfsFiberArray object (PfsSingle, PfsObject or PfsStar).

        These objects contain the spectrum in the fluxTable attribute, which
        lists all pixels of all arms. This method extracts the spectrum of a
        single arm with either `arm_limits` or `arm_mask` specified.

        Parameters
        ----------
        data : PfsFiberArray
            The PfsFiberArray object.
        spec : Spectrum
            The Spectrum object to fill.
        arm_limits : tuple
            The wavelength limits of the arm.
        arm_mask : array-like
            A mask defining the pixels of the arm.
        """

        # TODO: What if the arms overlap?

        # TODO: What if arm doesn't exist for a certain exposure? How to tell?
        #       Is metadata consistent with the fluxtable?

        if data.nVisit != 1:
            raise NotImplementedError('Only one visit per spectrum is supported')
        
        # Get coordinates, observation time, airmass
        spec.id = data.target.objId

        spec.ra = data.target.ra
        spec.dec = data.target.dec

        spec.redshift = np.nan
        spec.redshift_err = np.nan

        spec.exp_count = 1              # TODO
        spec.exp_time = np.nan
        spec.seeing = np.nan
        spec.ext = np.nan
        
        spec.mjd = np.nan
        spec.airmass = np.nan

        spec.snr = np.nan
        spec.mag = np.nan

        spec.spectrograph = data.observations.spectrograph[0]
        spec.fiberid = data.observations.fiberId[0]

        if spec.target is None:
            spec.target = data.target
        
        shape = np.atleast_1d(data.observations.visit).shape
        spec.observations = Observations(
            visit = np.atleast_1d(data.observations.visit),
            # If the arms are specified, override the metadata
            arm = np.full(shape, arm) if arm is not None else np.atleast_1d(data.observations.arm),
            spectrograph = np.atleast_1d(data.observations.spectrograph),
            pfsDesignId = np.atleast_1d(data.observations.pfsDesignId),
            fiberId = np.atleast_1d(data.observations.fiberId),
            pfiNominal = np.atleast_2d(data.observations.pfiNominal),
            pfiCenter = np.atleast_2d(data.observations.pfiCenter),
            obsTime = np.full(data.observations.visit.shape, Identity.defaultObsTime),
            expTime = np.full(data.observations.visit.shape, Identity.defaultExpTime),
        )

        if len(data.observations) == 1:
            spec.identity = Identity(
                visit = data.observations.visit[0],
                arm = arm if arm is not None else data.observations.arm[0],
                spectrograph = data.observations.spectrograph[0],
                pfsDesignId = data.observations.pfsDesignId[0],
                obsTime = data.observations.obsTime[0],
                expTime = data.observations.expTime[0],
            )
        else:
            # TODO: how do we load coadded spectra?
            logger.warning(f'Multiple observations in PfsFiberArray object for spectrum {spec.get_name()}, cannot generate a single identity.')
            spec.identity = None

        # Extract the spectrum

        # nm -> A
        wave = Physics.nm_to_angstrom(data.fluxTable.wavelength)

        # nJy -> erg s-1 cm-2 A-1
        flux = 1e-32 * Physics.fnu_to_flam(wave, data.fluxTable.flux)
        flux_err = 1e-32 * Physics.fnu_to_flam(wave, data.fluxTable.error)
        raise NotImplementedError('flux_sky extraction not implemented yet.')
        flux_sky = None
        mask = data.fluxTable.mask

        # Covariances 
        # TODO: these are not used anywhere yet and empty in PfsCalibrated files
        #       don't forget to convert from nJy to erg s-1 cm-2 A-1 if you use them
        spec.covar = data.covar
        spec.covar2 = data.covar2

        # TODO: Check class type here if necessary. PfsSingle and PfsObject are both flux-calibrated.
        spec.is_flux_calibrated = True

        spec.mask_bits = 0
        spec.mask_flags = self.__get_mask_flags(data)

        self.__set_data_vectors(spec, wave, flux, flux_err, flux_sky,
                                mask, data.flags['UNMASKEDNAN'],
                                wave_mask, wave_limits)

        filename = data.filenameFormat % dict(**data.target.identity, visit=data.observations.visit[0])
        spec.history.append(f'Loaded from PfsFiberArraySet `{filename}`.')
    
    def read_from_pfsConfig(self, pfsConfig: PfsConfig, spec, arm=None, objid=None, fiberid=None, index=None):
        """
        Read the spectrum header from a PfsConfig object. This information is
        not available in the PfsFiberArraySet objects.
        """
        
        if index is None:
            if fiberid is not None:
                index = np.where(pfsConfig.fiberId == fiberid)[0][0]
            elif objid is not None:
                index = np.where(pfsConfig.objId == objid)[0][0]
            else:
                raise ValueError('Either fiberId or objId must be specified if index is None.')

        if fiberid is None:
            fiberid = pfsConfig.fiberId[index]

        if objid is None:
            objid = pfsConfig.objId[index]

        spec.id = objid
        spec.catid = pfsConfig.catId[index]

        spec.ra = pfsConfig.ra[index]
        spec.dec = pfsConfig.dec[index]

        spec.redshift = np.nan
        spec.redshift_err = np.nan

        spec.exp_count = 1              # TODO
        spec.exp_time = np.nan
        spec.seeing = np.nan
        spec.ext = np.nan
        
        spec.mjd = np.nan
        spec.airmass = np.nan

        spec.snr = np.nan
        spec.mag = np.nan

        spec.spectrograph = pfsConfig.spectrograph[index]
        spec.fiberid = pfsConfig.fiberId[index]
        spec.fiber_status = FiberStatus(int(pfsConfig.fiberStatus[index]))

        if spec.target is None:
            spec.target = Target(
                catId = int(pfsConfig.catId[index]),
                tract = int(pfsConfig.tract[index]),
                patch = str(pfsConfig.patch[index]),
                objId = int(pfsConfig.objId[index]),
                ra = float(pfsConfig.ra[index]),
                dec = float(pfsConfig.dec[index]),
                targetType = pfsConfig.targetType[index],
            )

        # pfsConfig doesn't always have the fiberFlux so use whichever is available
        spec.target.fiberFlux = {}
        spec.target.psfFlux = {}
        spec.target.totalFlux = {}
        for target_flux, config_flux in zip(
            [spec.target.fiberFlux, spec.target.psfFlux, spec.target.totalFlux],
            [pfsConfig.fiberFlux[index], pfsConfig.psfFlux[index], pfsConfig.totalFlux[index]],
        ):
            for j, filter_name in enumerate(pfsConfig.filterNames[index]):
                if filter_name is not None and filter_name != 'none' and \
                    np.isfinite(config_flux[j]) and not np.isnan(config_flux[j]):
                
                    target_flux[filter_name] = float(config_flux[j])

        shape = np.atleast_1d(pfsConfig.visit).shape
        spec.observations = Observations(
            visit = np.atleast_1d(pfsConfig.visit),
            # If the arms are specified, override the metadata
            arm = np.full(shape, arm) if arm is not None else np.atleast_1d(pfsConfig.arms),
            spectrograph = np.atleast_1d(pfsConfig.spectrograph[index]),
            pfsDesignId = np.atleast_1d(pfsConfig.pfsDesignId),
            fiberId = np.atleast_1d(pfsConfig.fiberId[index]),
            pfiNominal = np.atleast_2d(pfsConfig.pfiNominal[index]),
            pfiCenter = np.atleast_2d(pfsConfig.pfiCenter[index]),
            obsTime = np.atleast_1d(Identity.defaultObsTime),
            expTime = np.atleast_1d(Identity.defaultExpTime),
        )

        # Extract Pfs header information, this is different what the
        # data model uses for the identity, we collect all fields here that
        # are necessary to uniquely identify the spectrum
        identity = Identity(
            visit = int(pfsConfig.visit),
            arm = arm if arm is not None else pfsConfig.arms,
            spectrograph = int(pfsConfig.spectrograph[index]),
            pfsDesignId = int(pfsConfig.pfsDesignId),
            obsTime = Identity.defaultObsTime,
            expTime = Identity.defaultExpTime
        )
        
        if spec.identity is None:
            spec.identity = identity
        else:
            spec.identity = merge_identity(spec.identity, identity, arm=arm)
            

        filename = pfsConfig.fileNameFormat % (pfsConfig.pfsDesignId, pfsConfig.visit)
        spec.history.append(f'Loaded from PfsFiberArraySet `{filename}`, index={index}.')
    
    def read_from_pfsFiberArraySet(self, data, spec, arm=None,
                                   fiberid=None, index=None,
                                   wave_limits=None, wave_mask=None):
    
        if index is None:
            if fiberid is not None:
                index = np.where(data.fiberId == fiberid)[0][0]
            else:
                raise ValueError('Either fiberId or objId must be specified if index is None.')
        
        # Extract the spectrum

        # nm -> A
        wave = Physics.nm_to_angstrom(data.wavelength[index])
        
        # nJy -> erg s-1 cm-2 A-1
        flux = data.flux[index]
        flux_err = np.sqrt(data.variance[index])
        flux_sky = data.sky[index]

        mask = data.mask[index].astype(np.uint32)
        
        # TODO: covariances? norm?
        # data.covar - (nfiber, 3, nwave) flux covariance band matrix, still all nan
        # data.norm - normalization factor for each spectrum - can we use it for anything?

        # TODO: Check class type here if necessary. PfsMerged and PfsArm are both uncalibrated
        spec.is_flux_calibrated = False
       
        spec.mask_bits = 0
        spec.mask_flags = self.__get_mask_flags(data)

        self.__set_data_vectors(spec, wave, flux, flux_err, flux_sky,
                        mask, data.flags['UNMASKEDNAN'],
                        wave_mask, wave_limits)
        
        if spec.identity is None:
            spec.identity = data.identity
        else:
            spec.identity = merge_identity(spec.identity, data.identity, arm=arm)

        filename = data.getFilename(data.identity)
        spec.history.append(f'Loaded from PfsFiberArraySet `{filename}`, index={index}.')

    def __set_data_vectors(self, spec,
                           wave, flux, flux_err, flux_sky,
                           mask, unmasked_nan_flag,
                           wave_mask, wave_limits):
        
        # Apply the arm mask
        if wave_mask is None:
            if wave_limits is not None:
                wave_mask = (wave >= wave_limits[0]) & (wave <= wave_limits[1])
            else:
                wave_mask = ()

        if isinstance(wave_mask, np.ndarray) and wave_mask.sum() == 0:
            logger.warning(f'No data points found in the specified wavelength range for spectrum {spec.get_name()}.')
            return None

        spec.wave = wave[wave_mask]
        spec.wave_edges = Binning.find_wave_edges(spec.wave)
        spec.flux = flux[wave_mask]
        spec.flux_err = flux_err[wave_mask]
        spec.flux_sky = flux_sky[wave_mask] if flux_sky is not None else None
        spec.mask = mask[wave_mask]

        # Make sure pixels with nan and inf are masked
        spec.mask = np.where(np.isnan(spec.flux) | np.isinf(spec.flux) | np.isnan(spec.flux_err) | np.isinf(spec.flux_err),
                             spec.mask | unmasked_nan_flag,
                             spec.mask)

        spec.resolution = np.round(np.median(0.5 * (spec.wave[1:] + spec.wave[:-1]) / np.diff(spec.wave)), -3)
        spec.is_wave_regular = False
        spec.is_wave_lin = False
        spec.is_wave_log = False
        
    def __get_mask_flags(self, pfsSingle):
        # Get the dictionary from the PFS data model object because we need to be
        # compatible with the rest of the GA spectrum library
        return { v: k for k, v in pfsSingle.flags.flags.items() }
    
    def __calculate_params(self, spec):
        # TODO: read MJD from somewhere
        # Convert datetime to MJD using astropy
        # Create datetime with UTC time zone (Hawaii: UTC - 10)
        spec.mjd = Astro.datetime_to_mjd(datetime(2023, 7, 24, 14, 0, 0, tzinfo=pytz.timezone('UTC')))
        spec.alt, spec.az = Astro.radec_to_altaz(spec.ra, spec.dec, spec.mjd)
        spec.airmass = 1 / np.cos(np.radians(90 - spec.alt))

    def read_from_pfsTargetSpectra(self, data, spec, arm=None, objid=None,
                                   wave_limits=None, wave_mask=None):
        
        for target in data.keys():
            if (objid is None or target.identity['objId'] == objid) \
                and (arm is None or arm in data[target].observations.arm[0]):
                
                return self.read_from_pfsFiberArray(data[target], spec, arm=arm,
                                                    wave_limits=wave_limits,
                                                    wave_mask=wave_mask)

        raise ValueError(f'Arm {arm} or objId {objid} not available in PfsTargetSpectra object.')