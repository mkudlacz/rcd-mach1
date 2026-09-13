#!/usr/bin/env python3
"""Browse Matt's favorited Internet Archive concerts (No Tape Left Behind /
aadamjacobs collection) in an iPod-style column view: Browse encoder scrolls
artists, press drills into that artist's shows, press again starts playing
that show one track at a time. Once a show is playing, turning Browse skips
directly to the next/previous track (no press needed) and the screen shows
"Track N of M" instead of a cycling animation. A separate dedicated Back
button (the WM8960 HAT's spare GPIO17 pin) backs out a level — Tracks to
Shows, then Shows to Artists. Volume's mute is disabled for now since that
encoder's VCC still isn't wired (noisy without it). Real artist/venue/artwork
pulled live from IA's own metadata API — nothing here is invented. Not the
real app — a bring-up test."""
import sys
import os
import re
import json
import time
import datetime
import urllib.request
import subprocess
import threading
import http.server
sys.path.append('/home/rcd_admin/LCD_Module_RPI_code/RaspberryPi/python')
from lib import LCD_1inch69
from PIL import Image, ImageDraw, ImageFont
from gpiozero import RotaryEncoder, Button
from signal import pause

FAVORITE_IDS_RAW = "ajc01146_superchunk2001-11-16,ajc01085_superchunk1998-02-22,ajc01084_superchunk1997-10-23,ajc01090_superchunk1997-10-22,ajc01094_stereolab-2006-03-11,ajc01075_stereolab-2004-04-07,ajc01307_stereolab-1997-11-13,ajc01306_stereolab-1996-05-10,ajc02580_lungfish_1996-04-09,ajc02581_lungfish_1992-09-23,ajc02582_lungfish_1994-04-22,ajc02118_ashtray_boy_1992-07-23,ajc02111_ashtray_boy_1993-11-01,ajc02112_ashtray_boy_1993-11-17,ajc02115_ashtray_boy_1994-11-06,ajc02116_ashtray_boy_1995-10-20,ajc02114_ashtray_boy_1995-12-29,ajc00038_ashtray_boy_1996-10-03,ajc00215_ashtray_boy_1997-09-13,ajc02659_ashtray_boy_1997-09-23,ajc02658_ashtray_boy_1997-10-07,ajc02663_ashtray_boy_1999-12-22,ajc02655_ashtray_boy_2000-01-23,ajc02664_ashtray_boy_2002-12-22,ajc02665_ashtray_boy_2007-07-17,ajc02660_ashtray_boy_2011-09-25,ajc02703_ashtray_boy_2011-10-11,ajc0259_ashtrayboy2013-12-27,ajc01883_ashtray_boy_2016-02-28,ajc00901_portastatic2003-04-09,ajc02572_the-replacements-1987-08-07,ajc02667_rem1987-11-04.aud,ajc02672_rem1987-11-05.sdchk.aud,ajc02573_the-replacements-1987-11-14,ajc01740_alexchilton1987-12-19,ajc00724_john-cale-1987-01-30,ajc01344_jesus-and-mary-chain-1986-03-23,ajc02571_thereplacements1986-04-11,ajc01170_mekons1986-06-29.ajcproject,ajc00917_sonic-youth-1986-07-17,ajc02668_rem1986-10-19.aud.flac24,ajc02362_bbragg1986-12-04.ajcproject,ajc02568_nickcaveandthebadseeds1986-10-24,ajc00770_minutemen1985-05-03.ajcproject,ajc02258_dm1985-03-22,ajc02686_acertain-ratio-1985-08-06,ajc01302_sonic-youth-1985-08-11soundcheck,ajc02569_nick-cave-1985-10-24,ajc01343_jesus-and-mary-chain-1985-12-14,huskerdu1984-06-16,ajc02077_thecure1984-11-09,ajc00855_dbs1984-12-05,huskerdu1984-10-14,ajc02681_acertain-ratio-1984-08-17,ajc00861_feelies_1988-03-19,ajc02551_CVB1988-07-15.ajcproject,ajc02871_theymightbegiants1988-04-15,ajc02338_bdp1988-05-18,ajc02170_bastro1988-07-03,ajc01173_mekons1988-07-15.ajcproject,ajc03018_thesugarcubes1988-08-11,ajc02106_art-ensemble-of-chicago-1988-08-31,ajc01215_pere-ubu-1988-09-23,ajc02552_CVB1988-10-08.ajcproject,ajc02872_theymightbegiants1988-10-28,ajc00916_sonic-youth-1988-11-05,mek1988-11-19.shnf,ajc02430_dinosaur-jr-1989-03-25,ajc02697_afghanwhigs1989-06-07,ajc00795_nirvana-1989-07-08,ajc02694_afghan-whigs-1989-07-19,ajc01216_pere-ubu-1989-07-16,ajc02698_afghan-whigs_1989-10-18,ajc02250_big-chief-1989-10-28,ajc02235_fugazi1989-11-29.ajcproject,ajc02236_fugazi1990-06-14.ajcproject,ajc02292_bastro-1990-08-02,ajc02274_archers-of-loaf-1994-08-04,ajc02273_archers-of-loaf-1994-02-12,ajc02298_archersofloaf1995-02-12,ajc02301_archersofloaf1993-11-24,ajc02300_archersofloaf1993-11-22,ajc02597_dinosaur-jr-1993-04-10,ajc01639_make-up_1996-06-16,ajc02048_courtney-barnett-2018-07-20,ajc01739_alexchilton_1987-10-07,abird2004-08-19,ajc00934_abird2003-09-06.ajcproject,ajc03019_bailter_space_1994-04-23,ajc02142_bailter_space_1995-07-14,ajc02075_beathappening1991-02-28,ajc02182_bedhead-1994-05-20,ajc02183_bedhead-1994-05-21,ajc02184_bedhead-1995-04-07,ajc0321_mekons2015-07-11.ajcproject,ajc00322_mekons2015-07-10.ajcproject,ajc00765_mekons2008-03-25.ajcproject,ajc00764_mekons2008-03-25.ajcproject,Mekons2007-10-12,ajc01182_mekons2007-10-12.ajcproject,ajc00763_mekons2007-09-28.late.ajcproject,ajc01181_mekons2007-09-28.early.ajcproject,mekons2004-03-28,mekons2004-03-27,ajc01179_mekons2003-07-11.ajcproject,ajc00906_mekons2002-09-14.ajcproject,ajc0904_mekons2002-09-13.ajcproject,ajc00905_mekons2002-09-13.ajcproject,ajc00903_mekons2002-09-12.ajcproject,mekons2002-03-04,ajc01178_mekons2002-03-04.ajcproject,mekons2001-10-14.alternative,ajc03159_pavement-1997-02-17,ajc03160_pavement-1997-02-15,ajc00812_pavement1992-06-13,ajc00811_pavement1992-06-12,ajc00810_pavement1992-06-10,ajc01214_pavement-1992-06-07,ajc03196_minutemen1985-11-03.ajcproject,ajc03201_new_order_1985-08-06,ajc03202_new_order_1986-11-21,ajc03200_new_order_1987-08-16,ajc03172_rachels_1996-02-25_aud,ajc03173_rachels_1996-02-25_sbd,ajc03187_nirvana-1989-09-30,ajc02985_tortoise2012-12-20.ajcproject,ajc02984_sea-and-cake-2012-12-20,ajc02982_kimdeal2012-12-18,ajc03161_mp2002-02-23.ajcproject,ajc02960_pinback2012-11-17.ajcproject,ajc02979_fred-armisen-2012-12,ajc02833_lou-barlow-2012-08-16,ajc00965_loubarlow2005-03-13,ajc02914_low1998-10-10.ajcproject,ajc02913_low1998-04-03.ajcproject,ajc02912_low1997-11-07.ajcproject,ajc01467_low1996-04-26.ajcproject,ajc01290_stimms-farmisen1998-04-05.ajcproject,ajc01289_stimms-farmisen1997-12-27.ajcproject,ajc01288_stimms-farmisen1997-05-15.ajcproject,ajc01060_pinback2003-03-18.ajcproject,ajc01059_pinback2003-03-30.ajcproject,ajc01020_pinback2004-04-17.ajcproject,ajc01010_pinback2006-04-30.ajcproject,ajc02809_pinback2012-06-17.ajcproject,ajc01834_pinback2014-09-19.ajcproject,ajc03017_thesugarcubes1987-12-11,ajc02553_CVB1987-10-31.ajcproject,huskerdu1987-10-09,ajc02555_cannanes_1991-05-04,ajc02556_cannanes_1996-03-07,ajc01514_reports_1997-07-26,ajc01515_reports_1997-10-17,ajc01681_busdriver-2008-09-12,ajc01331_lemonheads-2009-06-19,ajc01184_mob2002-11-22.ajcproject,mob2004-10-23.flac16,ajc00775_mob2006-07-30.ajcproject,ajc00776_mob2007-01-12.ajcproject,ajc00777_mob2007-11-16.ajcproject,ajc01185_mob2010-07-30.ajcproject,ajc00778_mob2010-07-31.ajcproject,ajc02856_mob2012-09-29.ajcproject,ajc01072_slint-2005-03-26,ajc00708_guided-by-voices-1994-10-01,huskerdu1985-06-23.early,huskerdu1985-06-23.late,ajc00860_thefeelies1986-09-26,ajc00581_cvb2003-01-18.ajcproject,ajc00580_CVB2003-01-18.early.ajcproject,mek1987-05-01.shnf,ajc01172_mekons1987-05-03.ajcproject,ajc01559_acollective2002-04-04.ajcproject,ajc02607_l7-1989-09-14,ajc02237_fugazi1991-08-06.ajcproject,ajc00699_fugazi1991-08-08.ajcproject,ajc01324_uncle-tupelo-1991-10-04,ajc01325_uncle-tupelo-1992-11-08,ajc02110_ashtray_1992-10-07,ajc02117_randall_lee_1992-06-06,ajc02987_afghanwhigs_1992-05-15,ajc02699_afghanwhigs1992-02-28,ajc02862_wilco-2011-12-13,ajc00992_wire_2002-09-14,ajc00895_wire_2003-06-25,0134_wire2013-07-19,ajc00256_wire_2015-06-11,ajc00258_wire_2015-06-12,ajc00257_wire_2015-06-13,ajc00255_wire2015-06-13,ajc01997_wire_2017-09-16,ajc02220_versus1993-06-03,ajc02216_versus1993-11-13,ajc02217_versus1994-06-11,ajc02218_versus1994-09-30,ajc02215_versus1996-05-11,ajc02787_versus1996-11-02,ajc02788_versus1996-11-02,ajc02789_versus1997-04-12,ajc02790_versus1998-05-28,ajc02785_versus2000-05-11,ajc02786_versus2000-10-26,ajc00887_versus2003-01-11,ajc00888_versus2004-04-10,ajc01489_trans-am-1996-06-07,ajc01319_tortoise2005-07-16.ajcproject,ajc01087_tobinsprout2003-05-23,ajc02873_theymightbegiants1988-12-16early,ajc02874_theymightbegiants1988-12-16late,ajc00987_the_wedding_present_2005-04-23,ajc01005_the_wedding_present_2005-04-24,ajc00988_wedding-present-2006-03-12,ajc00876_the_wedding_present_2010-04-16,ajc02753_wedding-present-2012-03-27,ajc01746_wedding-present-2017-04-21,ajc02030_the-wedding-present_2018-03-26,ajc00875_unicorns2003-12-04,ajc01131_the_shins_2001-08-24,ajc01132_theshins2002-08-02,ajc01089_sea-and-cake-2011-05-21,ajc01088_sea-and-cake-2002-11-29,ajc00212_the_regrets_1997-08-30,ajc02674_thegoodlife2001-11-16,ajc02673_thegoodlife2003-03-07,ajc00962_folk_implosion_2000-02-29,ajc00963_folk_implosion_2000-02-29,ajc00685_flaming-lips-2003-05-03,ajc00854_creation_2002-09-18,ajc00852_clean_2003-06-07,ajc02766_the_clean_2010-09-30,ajc01826_the_clean_2014-08-18,0208_breeders_2013-12-14,ajc02944_anniversary2001-04-08.ajcproject,ajc02945_anniversary2002-05-26.ajcproject,ajc02207_amps1995-10-31,ajc01308_television2001-05-10,ajc00190_teen-idols-1996-10-10,ajc01427_starlightmints2007-05-03,ajc01091_spoon2003-06-21.ajcproject,ajc00050_spent_1996-11-08,ajc00918_sonicyouth2002-08-17,ajc00919_sonic-youth-2002-08-18,ajc00920_sonicyouth2006-08-05,ajc00921_sonic-youth-2007-07-13,ajc01304_sonic-youth-2009-06-27,ajc01305_sonic-youth-2009-06-28,ajc00329_slint2014-05-10,ajc01336_sharonjones-dapkings2005-02-18,ajc01076_sebadoh-2004-04-20,ajc02715_sebadoh-2011-10-30,ajc02834_sebadoh-2012-08-16,ajc0240_sebadoh_2013-11-10,0186_sebadoh2015-05-29,ajc0183_prekop-prewitt-2015-06-27,ajc01366_roky-erickson-2006-06-24,0132_reggiewatts2013-07-13,0130_reggiewatts2013-07-13,0131_reggiewatts2013-07-13,ajc00268_reggiewatts2015-07-11.ajcproject,ajc00815_pele-2003-12-22,ajc01013_pedro-the-lion-1999-03-03,ajc01014_pedro-the-lion-2001-07-07early,ajc00813_pedrothe-lion-2001-07-07,otc2005-07-29.mtrx.flac.16,ajc00800_otc2005-07-30.ajcproject,ajc02570_nickcaveandthebadseeds1989-02-18,ajc00784_nelscline2006-07-30.ajcproject,ajc00950_mogwai1997-10-15.ajcproject,ajc00954_mogwai1997-10-15.ajcproject,ajc00953_mogwai1999-09-10.ajcproject,ajc01187_mogwai2003-10-02.ajcproject,ajc01188_mogwai2011-04-29.ajcproject,ajc00323_mogwai2014-05-16.ajcproject,ajc01970_metz_2017-03-04,ajc01971_metz_2017-03-05,ajc01987_metz_2017-06-24,ajc0232_macmccaughan2015-07-23,ajc00092_lftwc_1997-10-12,ajc00245_lftwc_1999-02-13,ajc00296_liz-phair-1999-03-14,0143_lee-ranaldo-2013-05-27,ajc0229_lee-ranaldo-2013-10-13,ajc01629_laminated-cat-2010-04-30,ajc03020_karlhendrickstrio1993-12-31,ajc03021_karlhendrickstrio1994-04-23,ajc01627_karate-1996-06-21,ajc02512_jonathan-richman-1996-10-02,ajc02992_jflumberob-2007-05-31,ajc01828_jadfairdanielson2014-09-08,ajc01285_imperial-teen-2002-10-25,ajc00714_headoffemur2003-06-21,ajc01117_head_of_femur_2004-02-10,ajc01245_head_of_femur_2003-08-28,ajc01243_head_of_femur_2004-01-16,ajc01118_head_of_femur_2005-01-14,ajc00716_head_of_femur_2005-02-27,ajc01103_head_of_femur_2005-07-30,gbv-1995-04-05-chicago,ajc00710_guided-by-voices-1995-04-06,ajc00711_gbv-1999-12-10,0162_grifters-2015-01-15,ajc02456_fugazi1993-05-28.ajcproject,fajc02455_fugazi1993-05-29.ajcproject,ajc02457_fugazi1993-09-03.ajcproject,ajc02450_fuck1996-03-27,ajc01542_frenchkicks2007-01-10,ajc01850_dungen-2015-10-12,ajc01461_drdog2007-01-11,ajc02434_dirty-three-1995-03-21,ajc02435_dirty-three-1995-05-20,ajc02436_dirty-three-1997-11-07,ajc02814_dinosaur-jr-2012-06-22,ajc02815_dinosaur-jr-2012-06-23,ajc00102_cursive_1997-11-30,ajc00587_capn-jazz-2010-07-17,ajc00588_capn-jazz-2010-07-18,ajc00579_camera-obscura-2004-07-21,ajc00943_bright_eyes_2003-07-30,0124_breeders2013-07-20,ajc02350_boys_life_1994-12-22,ajc02351_boys-life-1995-01-28,ajc02352_boys-life-1995-02-25,ajc02353_boys-life-1995-03-01,ajc02354_boys-life-1995-06-09,ajc02355_boys-life-1995-08-18,ajc02356_boys-life-1995-08-28,ajc01628_boys_life_1996-06-21,ajc02308_blonde-redhead-1995-11-21,ajc02309_blonde-redhead-1996-05-23,ajc02159_blast-off-country-style_1994-09-30,ajc02160_blastoffcountrystyle_1996-04-08,ajc00899_big-star-1999-05-06,ajc02248_bettie1993-03-27,ajc02247_bettie1993-10-29,ajc02249_bettie1997-05-21,ajc02678_bettieserveert2003-04-04,ajc02296_bastro-1989-01-06,ajc02293_bastro-1991-01-13,ajc02289_bastro-1991-07-06,ajc02290_bastro-1991-09-11,ajc02294_bastro1991-09-21,ajc02194_air_miami_1994-09-30,ajc02196_air-miami-1995-02-24,ajc02195_air-miami-1995-10-13,ajc00069_lambchop_1997-05-31,ajc00748_lambchop2002-03-09,ajc03221_thesmiths_1986-08-15,ajc03220_thesmiths_1985-06-07,ajc03203_faithnomore_1987-06-13,ajc03218_jefftweedy_2002-06-12,ajc00789_neutralmilkhotel1997-05-01,ajc01962_air-credits-2017-02-19,ajc01693_roots-of-orchis-2000-07-24,ajc02696_theafghanwhigs_1989-03-24,ajc02695_theafghanwhigs_1991-05-23,ajc02539_markrobinson_2000-10-26,ajc02897_alexchilton_1992-01-25,ajc02527_rjd2_2004-05-20,ajc03424_sixfingersatellite_1993-07-18,ajc03212_publicenemy_2008-07-18,ajc03483_sineadoconnor_1988-04-11,ajc03425_sixfingersatellite_1993-09-26,ajc03199_neworder_1987-12-10,ajc02544_rocketfromthecrypt_2000-12-02,ajc02898_ray-davies-1996-11-16,ajc03431_chavez_1996-12-03,ajc03432_chavez_1997-09-16,ajc03078_thechills_2019-02-27,ajc02523_rivalschools_2001-09-27,ajc02524_rivalschools_2001-12-11,ajc02199_all-1989-05-26,ajc00706_gorkys-zygotic-mynci-2002-03-07,ajc03523_wilco1994-11-23,ajc03197_sfseals_1995-10-20,ajc03574_thechills_1987-12-11,ajc03611_thepixies_1989-08-10,ajc03605_califone_2000-03-13,ajc03566_trenchmouth_1990-12-16,ajc03600_socialdistortion_1992-05-08,ajc03598_guidedbyvoices_1995-09-13,ajc03595_cameraobscura_2004-07-21,ajc03583_thechills_1992-09-27,ajc03582_thechills_1992-09-26,ajc03581_thechills_1992-09-25,ajc03580_thechills_1990-05-26,ajc03579_thechills_1990-04-28,ajc03578_thechills_1990-04-30,ajc03577_thechills_1990-04-30,ajc03576_thechills_1990-04-28,ajc03194_silverscooter_2001-04-21,ajc03517_galaxie500_1989-03-29,ajc03505_jefftweedy_2000-10-02,ajc03080_thedreamsyndicate_2019-06-01,ajc03058_metz_2013-05-12,ajc02896_alexchilton_1990-11-10,ajc03569_x_1984-10-12,ajc02951_squarepusher2012-11-03,ajc03626_stereolab_1993-10-15,ajc03625_stereolab_1993-10-13,ajc03621_stereolab_1993-12-09,ajc03617_rodan_1994-02-11,ajc03614_rodan_1993-10-23,ajc03613_pixies_1988-06-04,ajc03610_pixies_1989-09-15,ajc03609_pixies_1992-01-31,ajc03567_tortoise_2004-05-20,ajc03529_tortoise_1996-01-06,ajc03516_galaxie500_1990-10-12,ajc03111_thurstonmooregroup_2019-12-13,ajc03630_stereolab_1997-11-12,ajc03628_stereolab_1993-10-17,ajc03627_stereolab_1993-10-16,ajc03624_stereolab_1993-10-17,ajc03623_stereolab_1995-07-31,ajc03113_wire_2020-03-04,ajc03109_jefftweedy_2019-11-25,ajc03615_rodan_1993-11-12"
FAVORITE_IDS = [i.strip() for i in FAVORITE_IDS_RAW.split(",") if i.strip()]

CACHE_DIR = os.path.expanduser("~/ia_art_cache")
os.makedirs(CACHE_DIR, exist_ok=True)

INDEX_CACHE_FILE = os.path.expanduser("~/ia_index_cache.json")
INDEX_CACHE_MAX_AGE = 7 * 24 * 3600  # refresh weekly; the collection grows over time

VENUE_CACHE_FILE = os.path.expanduser("~/ia_venue_cache.json")
VENUE_CACHE_MAX_AGE = 7 * 24 * 3600  # same cadence as the index cache

# Venue -> Chicago neighborhood data, straight from the NTLB web app
# (Internetarchiveplayer/js/chibar-venues.json, venue-overrides.json) — not
# reimplemented, the actual same files, kept next to this script.
_SOFTWARE_DIR = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(_SOFTWARE_DIR, "chibar-venues.json")) as f:
    _CHIBAR_RAW = json.load(f)
with open(os.path.join(_SOFTWARE_DIR, "venue-overrides.json")) as f:
    VENUE_OVERRIDES = json.load(f)

# NTLB excludes these non-neighborhood buckets from the scraped data —
# same SKIP set as app.js's own loader.
_CHIBAR_SKIP = {"Gone But Not Forgotten", "South Side", "Suburbs", "Beyond"}
CHIBAR = {k: v for k, v in _CHIBAR_RAW.items() if v.get("neighborhood") not in _CHIBAR_SKIP}


def normalize_venue_name(name):
    """Direct port of NTLB's own normalizeVenueName (app.js) — same
    normalization, so the same lookup keys match."""
    name = (name or "").lower()
    name = re.sub(r"^the\s+", "", name)
    name = re.sub(r"['‘’\"\.,:;!&\-]", "", name)
    name = re.sub(r"\s+", " ", name)
    return name.strip()


def get_venue_neighborhood(venue_name):
    """Direct port of NTLB's own getVenueNeighborhood (app.js): hand-
    curated overrides first, then exact match, then a starts-with fuzzy
    match (guarded to keys of at least 5 chars to avoid short-key false
    positives, e.g. "Metro" -> "Metropolis")."""
    key = normalize_venue_name(venue_name)
    if not key:
        return None
    if key in VENUE_OVERRIDES:
        return VENUE_OVERRIDES[key]["neighborhood"]
    if key in CHIBAR:
        return CHIBAR[key]["neighborhood"]
    if len(key) >= 5:
        for k, v in VENUE_OVERRIDES.items():
            if k.startswith(key) or key.startswith(k):
                return v["neighborhood"]
        for k, v in CHIBAR.items():
            if k.startswith(key) or key.startswith(k):
                return v["neighborhood"]
    return None

FONT_PATH = '/home/rcd_admin/LCD_Module_RPI_code/RaspberryPi/python/Font/Inter.ttf'
GOLD = (201, 162, 39)
ORANGE = (214, 122, 40)  # same accent as station_browser.py's "Live" orange, for consistency
NOW_PLAYING_BAND = (51, 51, 51)  # "80% grey" (print convention: 80% black) — replaces the orange band, 2026-09-13
DIM = (140, 140, 140)
FAINT = (90, 90, 90)
WHITE = (235, 235, 235)
BG = (17, 17, 17)
BORDER_COLOR = (48, 44, 34)
PAD = 22
BORDER_INSET = 8


def draw_frame_border(draw):
    draw.rounded_rectangle(
        [(BORDER_INSET, BORDER_INSET), (280 - BORDER_INSET, 240 - BORDER_INSET)],
        radius=14, outline=BORDER_COLOR, width=2,
    )


def inter(size, weight=400, opsz=32):
    font = ImageFont.truetype(FONT_PATH, size)
    try:
        font.set_variation_by_axes([opsz, weight])
    except Exception:
        pass
    return font


font_title = inter(24, weight=800)
font_item_sel = inter(19, weight=600)
font_item = inter(19, weight=400)
font_meta = inter(14, weight=400)
font_np_date_small = inter(16, weight=600)
font_np_giant = inter(40, weight=800)
font_np_date_big = inter(34, weight=700)

_font_cache = {}


def get_font(size, weight=800):
    key = (size, weight)
    if key not in _font_cache:
        _font_cache[key] = inter(size, weight=weight)
    return _font_cache[key]


def fit_text(draw, text, max_width, max_size, min_size, weight=800, step=2):
    """Shrink font size until the rendered text fits max_width — same
    shrink-to-fit idea as the web app's own 'Time Travel' bill-card CSS
    (which does this with actual DOM measurement), just done against PIL's
    text metrics instead. Font objects are cached so repeated sizes
    (the common case — most text doesn't change every frame) don't reload
    the TTF each time."""
    size = max_size
    while size > min_size:
        font = get_font(size, weight)
        if draw.textlength(text, font=font) <= max_width:
            return font
        size -= step
    return get_font(min_size, weight)


def line_height(font):
    ascent, descent = font.getmetrics()
    return ascent + descent


def truncate_to_width(draw, text, font, max_width):
    """Pixel-measured truncation with an ellipsis, not a guessed character
    count — needed once Shows-list rows went from a plain date to
    date+venue (much more length variance than a fixed slice handles well
    for both that and artist names in the same list)."""
    if draw.textlength(text, font=font) <= max_width:
        return text
    while text and draw.textlength(text + "…", font=font) > max_width:
        text = text[:-1]
    return text + "…" if text else ""


def format_date_pretty(date_str):
    """'2026-03-05...' -> 'Mar 5 2026', matching the web app's bill-date-full style."""
    try:
        d = datetime.datetime.strptime((date_str or "")[:10], "%Y-%m-%d")
        return f"{d.strftime('%b')} {d.day} {d.year}"
    except Exception:
        return (date_str or "")[:10]

disp = LCD_1inch69.LCD_1inch69()
disp.Init()
disp.clear()
disp.bl_DutyCycle(50)
import mirror
disp = mirror.wrap(disp)

print("Fetching your favorites' metadata from Internet Archive...")


def fetch_index():
    if os.path.exists(INDEX_CACHE_FILE):
        age = time.time() - os.path.getmtime(INDEX_CACHE_FILE)
        if age < INDEX_CACHE_MAX_AGE:
            print(f"Using cached collection index ({age / 3600:.1f}h old).")
            with open(INDEX_CACHE_FILE) as f:
                return json.load(f)
        print("Cached index is older than a week, refreshing...")

    url = ("https://archive.org/advancedsearch.php?q=collection:aadamjacobs"
           "&fl[]=identifier&fl[]=title&fl[]=creator&fl[]=date&fl[]=coverage"
           "&rows=9999&output=json")
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            data = json.load(r)
        docs = data["response"]["docs"]
    except Exception as e:
        if os.path.exists(INDEX_CACHE_FILE):
            print(f"Fetch failed ({e}), falling back to stale cache.")
            with open(INDEX_CACHE_FILE) as f:
                return json.load(f)
        raise

    try:
        with open(INDEX_CACHE_FILE, "w") as f:
            json.dump(docs, f)
    except Exception as e:
        print("Warning: could not write index cache:", e)
    return docs


docs = fetch_index()
by_id = {d["identifier"]: d for d in docs}

artists = {}
missing = 0
for fid in FAVORITE_IDS:
    d = by_id.get(fid)
    if not d:
        missing += 1
        continue
    artist = d.get("creator") or "Unknown Artist"
    if isinstance(artist, list):
        artist = artist[0]
    artists.setdefault(artist, []).append(d)

ARTIST_NAMES = sorted(artists.keys(), key=str.lower)
for name in ARTIST_NAMES:
    artists[name].sort(key=lambda d: d.get("date", ""))

print(f"Loaded {len(ARTIST_NAMES)} artists, {sum(len(v) for v in artists.values())} shows "
      f"({missing} favorited IDs not found in the collection index).")

LEVEL_ARTISTS = 0
LEVEL_SHOWS = 1
LEVEL_TRACKS = 2
level = LEVEL_ARTISTS
selected_artist = None
selected_show = None       # the doc currently playing/browsing tracks of
playing_artist = None      # the artist that actually owns selected_show — survives
                            # selected_artist getting cleared by backing out further
current_tracks = []        # [{"title":, "url":}, ...] for selected_show
current_venue = None       # best-effort parse, see extract_venue()
current_proc = None
# Guards the stop-old/start-new sequence in play_track(). Without it, a manual
# skip (rotate the Browse encoder) and the auto-advance watcher below both
# calling play_track() at nearly the same moment can each spawn their own
# mpg123 process — the same "two streams at once" race fixed in
# station_browser.py. Serializing here means the second call always waits
# for the first's old track to actually stop first.
playback_lock = threading.Lock()
# station_browser.py already learned the hard way that a shared SPI display
# touched by multiple independent timers/threads corrupts frames if
# unsynchronized — this file never got that same fix retrofitted, and the
# track-title scroll ticker below is the fastest-redrawing timer this file
# has had, so it can't go in without this.
display_lock = threading.Lock()

browse_enc = RotaryEncoder(5, 6, max_steps=0)
browse_btn = Button(12, bounce_time=0.1)

# WM8960 HAT's spare "Custom buttons" pin (GPIO17 / physical pin 11) — a real
# dedicated Back button, not a timing hack on Browse's own click anymore.
back_btn = Button(17, bounce_time=0.15)

vol_enc = RotaryEncoder(13, 16, max_steps=0)
vol_btn = Button(26, bounce_time=0.15)

volume = 75
muted = False
pre_mute_volume = 75
overlay_active = False
overlay_timer = None


def current_list():
    if level == LEVEL_ARTISTS:
        return ARTIST_NAMES
    if level == LEVEL_SHOWS:
        return artists.get(selected_artist, [])
    return current_tracks


def current_index():
    items = current_list()
    return browse_enc.steps % len(items) if items else 0


def get_artwork(identifier, size=(90, 90)):
    path = os.path.join(CACHE_DIR, identifier + ".jpg")
    if not os.path.exists(path):
        try:
            urllib.request.urlretrieve(f"https://archive.org/services/img/{identifier}", path)
        except Exception:
            return None
    try:
        return Image.open(path).convert("RGB").resize(size)
    except Exception:
        return None


def fetch_show_metadata(identifier):
    with urllib.request.urlopen(f"https://archive.org/metadata/{identifier}", timeout=30) as r:
        return json.load(r)


def extract_tracks(identifier, meta):
    files = meta.get("files", [])
    mp3s = [f for f in files if f.get("format") == "VBR MP3" and f.get("source") == "derivative"]
    if not mp3s:
        mp3s = [f for f in files if f.get("format") == "Flac" and f.get("source") == "original"]
    mp3s.sort(key=lambda f: (f.get("track") or f.get("name")))
    return [
        {
            "title": f.get("title") or os.path.splitext(f["name"])[0],
            "url": f"https://archive.org/download/{identifier}/{f['name']}",
        }
        for f in mp3s
    ]


def strip_tags(html):
    """<br/>, <br>, etc. inside a div's own content — the raw regex below
    only cares about div *boundaries*, so a div whose entire content is
    just a formatting tag (a blank spacer line in the original HTML) was
    surviving as a non-empty "candidate" string like the literal text
    "<br />", not being filtered out as blank. Confirmed 2026-09-13 from a
    real screenshot showing exactly that leaking into the venue line."""
    return re.sub(r"<[^>]+>", "", html).strip()


def header_lines(desc):
    """The artist/date/venue/city header block is written in genuinely
    inconsistent formats across this hand-curated, multi-decade,
    multi-contributor collection — confirmed 2026-09-13 by pulling real
    metadata for ~10 shows across different uploaders/eras. Three real
    conventions exist: (1) each field wrapped in its own <div>, always as
    the very first thing in the description; (2) fields separated by plain
    <br /> tags with no <div> wrapping at all; (3) fields separated by
    plain newlines with no HTML at all. The old version of this function
    only handled (1), which is why a description using (2) — <br />-only —
    leaked a literal '<br />' into the venue line: it was reading *later*,
    unrelated <div>-wrapped setlist entries instead, not the header.

    The <div> convention is only trusted when the description *starts*
    with a <div> — that's the one reliable signal that divs found anywhere
    later (which are often just the setlist track list, also <div>-wrapped)
    aren't being mistaken for header fields."""
    if desc.lstrip().startswith("<div>"):
        lines = [strip_tags(d) for d in re.findall(r"<div>(.*?)</div>", desc, re.DOTALL)]
    else:
        lines = [strip_tags(l) for l in re.sub(r"<br\s*/?>", "\n", desc).split("\n")]
    return [l for l in lines if l]


def extract_venue(meta):
    """Real venue names live in 'description' — see header_lines() for the
    real format variance. Once normalized to a line list, venue is
    empirically the 3rd header line (Artist, Date, Venue, [City, State]...)
    across every format convention observed. Not 100% consistent (a few
    records have a recording-equipment note in that slot instead, or omit
    a field) — the comma/"recording" guard below is a best-effort check
    against the known contamination cases, not a guarantee.

    Two fallbacks below, tried in order when the header-line approach
    doesn't yield anything: (1) at least one record (a Hüsker Dü show)
    crams everything into one combined line like "Hüsker Dü — The West
    End, Chicago IL, 16 Jun 1984" — venue is between the dash and the
    first comma there. (2) NTLB's own web app (Internetarchiveplayer/js/
    app.js, extractVenueName) parses "live at <venue>" out of the show
    title when description-parsing comes up empty — not literally the
    same underlying field (this collection's 'coverage' field is city,
    not venue, so NTLB's own coverage-first check doesn't apply here), but
    the title-regex fallback is a real second signal worth reusing."""
    desc = (meta.get("metadata", {}) or {}).get("description") or ""
    lines = header_lines(desc)

    if lines:
        m = re.match(r"^[^—\-\n]+[—\-]\s*([^,]+),", lines[0])
        if m:
            return m.group(1).strip()

    if len(lines) >= 3:
        candidate = lines[2]
        if "," not in candidate and "recording" not in candidate.lower():
            return candidate

    title = (meta.get("metadata", {}) or {}).get("title") or ""
    m = re.search(r"(?:live\s+)?at\s+([^,\d\(\[]+?)(?:\s+on\s+|\s+\d{4}|\s*[,\(\[\-]|$)", title, re.IGNORECASE)
    if m:
        return m.group(1).strip()
    return None


def build_venue_cache():
    """Precompute venue for every favorited show up front, so the Shows
    list can display it without a metadata fetch per row. Refreshed
    weekly, same cadence and tradeoff already accepted for the collection
    index cache — a real cost (one IA metadata fetch per show, ~350 of
    them on a stale cache) but a rare, once-a-week one. Runs synchronously
    at startup, same as the index fetch above; a cold cache means a real
    multi-minute wait before the app is interactive — worth watching live
    and revisiting as a background refresh if that proves disruptive."""
    cache = {}
    if os.path.exists(VENUE_CACHE_FILE):
        age = time.time() - os.path.getmtime(VENUE_CACHE_FILE)
        with open(VENUE_CACHE_FILE) as f:
            cache = json.load(f)
        if age < VENUE_CACHE_MAX_AGE:
            print(f"Using cached venue data ({age / 3600:.1f}h old).")
            return cache
        print("Cached venue data is older than a week, refreshing...")

    all_shows = [d for shows in artists.values() for d in shows]
    missing = [d for d in all_shows if d["identifier"] not in cache]
    if missing:
        print(f"Resolving venues for {len(missing)} shows (one-time weekly cost)...")
    for i, d in enumerate(missing):
        identifier = d["identifier"]
        try:
            meta = fetch_show_metadata(identifier)
            cache[identifier] = extract_venue(meta)
        except Exception as e:
            print(f"  Venue fetch failed for {identifier}: {e}")
            cache[identifier] = None
        if (i + 1) % 25 == 0:
            print(f"  ...{i + 1}/{len(missing)}")

    try:
        with open(VENUE_CACHE_FILE, "w") as f:
            json.dump(cache, f)
    except Exception as e:
        print("Warning: could not write venue cache:", e)
    return cache


SHOW_VENUES = build_venue_cache()


def show_label(d):
    """Date + venue for one Shows-list row — neighborhood goes on the
    Tracks/Now Playing view instead (see draw_tracks_view), where there's
    room for it without crowding this compact list."""
    date = format_date_pretty(d.get("date"))
    venue = SHOW_VENUES.get(d["identifier"])
    return f"{date} — {venue}" if venue else date


def draw_list():
    items = current_list()
    if not items:
        return
    idx = current_index()
    with display_lock:
        canvas = Image.new("RGB", (280, 240), BG)
        draw = ImageDraw.Draw(canvas)
        draw_frame_border(draw)

        title = "ARTISTS" if level == LEVEL_ARTISTS else selected_artist.upper()
        draw.text((PAD, PAD), title[:22], font=font_title, fill=GOLD)

        visible = 5
        start = max(0, min(idx - visible // 2, max(0, len(items) - visible)))
        y = 62
        for i in range(start, min(len(items), start + visible)):
            is_sel = (i == idx)
            label = items[i] if level == LEVEL_ARTISTS else show_label(items[i])
            color = GOLD if is_sel else DIM
            font = font_item_sel if is_sel else font_item
            label = truncate_to_width(draw, label, font, 280 - 2 * PAD)
            draw.text((PAD, y), label, font=font, fill=color)
            y += 27

        playing = selected_show is not None and current_proc is not None
        tag = f"Playing: {selected_show.get('creator')}" if playing else "press to select"
        draw.text((PAD, 214), tag[:34], font=font_meta, fill=FAINT)

        disp.ShowImage(canvas.rotate(90, expand=True))


TRACK_SCROLL_INTERVAL = 0.08
TRACK_SCROLL_PX = 4
track_title_scroll_x = 0
track_scroll_timer = None


def tick_track_scroll():
    global track_title_scroll_x, track_scroll_timer
    if level != LEVEL_TRACKS:
        track_scroll_timer = None  # self-terminating — don't tick forever once we've left Tracks
        return
    track_title_scroll_x += TRACK_SCROLL_PX
    if not overlay_active:
        draw_tracks_view()
    track_scroll_timer = threading.Timer(TRACK_SCROLL_INTERVAL, tick_track_scroll)
    track_scroll_timer.daemon = True
    track_scroll_timer.start()


def ensure_track_scroll_running():
    global track_scroll_timer
    if track_scroll_timer is None:
        track_scroll_timer = threading.Timer(TRACK_SCROLL_INTERVAL, tick_track_scroll)
        track_scroll_timer.daemon = True
        track_scroll_timer.start()


def draw_marquee_line(canvas, draw, text, font, y, color, box_left, box_width):
    """Long track titles scroll instead of shrinking — shrinking to fit
    (like the other lines here) makes a long title illegibly small; this
    keeps it readable at a fixed size and lets it loop across the width
    instead. Renders the text onto its own strip plus one blank gap, then
    pastes a scrolling box_width-wide window of it, wrapping the window
    across the strip's loop point for a seamless repeat instead of a jump."""
    text_w = max(1, int(draw.textlength(text, font=font)))
    h = line_height(font)
    if text_w <= box_width:
        draw.text((box_left + (box_width - text_w) / 2, y), text, font=font, fill=color)
        return
    ensure_track_scroll_running()
    gap_px = box_width // 2
    period = text_w + gap_px
    strip = Image.new("RGB", (period, h), BG)
    ImageDraw.Draw(strip).text((0, 0), text, font=font, fill=color)
    offset = track_title_scroll_x % period
    window = Image.new("RGB", (box_width, h), BG)
    part1 = strip.crop((offset, 0, min(offset + box_width, period), h))
    window.paste(part1, (0, 0))
    if part1.width < box_width:
        part2 = strip.crop((0, 0, box_width - part1.width, h))
        window.paste(part2, (part1.width, 0))
    canvas.paste(window, (box_left, int(y)))


def draw_tracks_view():
    """Concert-poster style: date/artist/venue/track-title as one tightly-
    grouped, vertically centered block, each of the first three lines
    auto-sized as large as it can be while still fitting the card's width;
    the track title scrolls instead (see draw_marquee_line) rather than
    shrinking, since a long track name shrunk to fit would be illegible.
    Below that, an orange band footer with the raw track position. Turning
    the Browse encoder here skips tracks directly."""
    d = selected_show
    if d is None or not current_tracks:
        return
    idx = current_index()
    with display_lock:
        canvas = Image.new("RGB", (280, 240), BG)
        draw = ImageDraw.Draw(canvas)
        draw_frame_border(draw)

        artist = d.get("creator") or "Unknown Artist"
        if isinstance(artist, list):
            artist = artist[0]
        date_pretty = format_date_pretty(d.get("date"))
        inner_w = 280 - 2 * PAD

        band_top, band_bottom = 188, 226
        divider_y = band_top - 8

        date_font = fit_text(draw, date_pretty, inner_w, max_size=20, min_size=13, weight=600)
        artist_font = fit_text(draw, artist, inner_w, max_size=48, min_size=22, weight=800)
        lines = [(date_pretty, date_font, GOLD, False)]
        lines.append((artist, artist_font, WHITE, False))
        if current_venue:
            neighborhood = get_venue_neighborhood(current_venue)
            venue_line = f"{current_venue} · {neighborhood}" if neighborhood else current_venue
            venue_font = fit_text(draw, venue_line, inner_w, max_size=22, min_size=14, weight=500)
            lines.append((venue_line, venue_font, DIM, False))
        track_title = current_tracks[idx]["title"]
        track_font = get_font(16, weight=600)
        lines.append((track_title, track_font, DIM, True))

        gap = 4  # tight — a deliberately small gap, not a spread-out list
        heights = [line_height(f) for _, f, _, _ in lines]
        total_h = sum(heights) + gap * (len(lines) - 1)
        zone_top, zone_bottom = PAD, divider_y - 6
        y = zone_top + max(0, (zone_bottom - zone_top - total_h) / 2)

        for (text, font, color, is_track), h in zip(lines, heights):
            if is_track:
                draw_marquee_line(canvas, draw, text, font, y, color, PAD, inner_w)
            else:
                w = draw.textlength(text, font=font)
                draw.text(((280 - w) / 2, y), text, font=font, fill=color)
            y += h + gap

        draw.line([(PAD, divider_y), (280 - PAD, divider_y)], fill=(45, 45, 45), width=1)
        draw.rectangle([(BORDER_INSET + 2, band_top), (280 - BORDER_INSET - 2, band_bottom)], fill=NOW_PLAYING_BAND)
        label = f"{idx + 1} of {len(current_tracks)}"
        label_font = get_font(20, weight=700)
        label_w = draw.textlength(label, font=label_font)
        label_h = line_height(label_font)
        draw.text(
            ((280 - label_w) / 2, band_top + (band_bottom - band_top - label_h) / 2),
            label, font=label_font, fill=WHITE,
        )

        disp.ShowImage(canvas.rotate(90, expand=True))


def stop_playback():
    global current_proc
    if current_proc is not None:
        current_proc.terminate()
        current_proc.wait()
        current_proc = None


current_track_index = 0
IDLE_REVERT_SECONDS = 8
idle_revert_timer = None


def cancel_idle_revert():
    global idle_revert_timer
    if idle_revert_timer is not None:
        idle_revert_timer.cancel()
        idle_revert_timer = None


def revert_to_now_playing():
    global level, selected_artist, idle_revert_timer
    idle_revert_timer = None
    if current_proc is not None and selected_show is not None:
        level = LEVEL_TRACKS
        selected_artist = playing_artist  # restore, in case backing out cleared it
        browse_enc.steps = current_track_index
        draw_tracks_view()


def arm_idle_revert():
    global idle_revert_timer
    cancel_idle_revert()
    if current_proc is not None and level != LEVEL_TRACKS:
        idle_revert_timer = threading.Timer(IDLE_REVERT_SECONDS, revert_to_now_playing)
        idle_revert_timer.daemon = True
        idle_revert_timer.start()


def watch_track_end(proc, idx):
    """When mpg123 exits on its own (track finished, not superseded by a
    manual skip or a new show), advance to the next track — this is what
    was missing: nothing previously watched for a track actually ending,
    so playback just stopped after whichever track was current."""
    proc.wait()
    if current_proc is proc and idx + 1 < len(current_tracks):
        play_track(idx + 1)


def play_track(idx):
    global current_proc, current_track_index, track_title_scroll_x
    with playback_lock:
        cancel_idle_revert()
        stop_playback()
        current_track_index = idx
        track_title_scroll_x = 0  # start each new track's marquee from the beginning
        print(f"Playing track {idx + 1} of {len(current_tracks)}: {current_tracks[idx]['title']}")
        current_proc = subprocess.Popen(["mpg123", "-q", current_tracks[idx]["url"]])
        threading.Thread(target=watch_track_end, args=(current_proc, idx), daemon=True).start()
    if not overlay_active:
        draw_tracks_view()


def play_show(d):
    global selected_show, playing_artist, current_tracks, current_venue, level
    print(f"Loading tracks for {d.get('title')}...")
    stop_playback()
    try:
        meta = fetch_show_metadata(d["identifier"])
        tracks = extract_tracks(d["identifier"], meta)
        venue = extract_venue(meta)
    except Exception as e:
        print("Failed to load tracks:", e)
        return
    if not tracks:
        print("No playable tracks found for this show.")
        return
    selected_show = d
    playing_artist = selected_artist
    current_tracks = tracks
    current_venue = venue
    level = LEVEL_TRACKS
    browse_enc.steps = 0
    play_track(0)


def on_rotate():
    if level == LEVEL_TRACKS:
        play_track(current_index())
    else:
        draw_list()
        arm_idle_revert()


def on_browse_pressed():
    global level, selected_artist
    if level == LEVEL_ARTISTS:
        selected_artist = ARTIST_NAMES[current_index()]
        level = LEVEL_SHOWS
        browse_enc.steps = 0
        draw_list()
        arm_idle_revert()
    elif level == LEVEL_SHOWS:
        play_show(artists[selected_artist][current_index()])
    # LEVEL_TRACKS: press does nothing for now — rotation alone drives tracks


def on_back_pressed():
    global level, selected_artist
    if level == LEVEL_TRACKS:
        level = LEVEL_SHOWS
        shows = artists.get(selected_artist, [])
        browse_enc.steps = shows.index(selected_show) if selected_show in shows else 0
        draw_list()
        arm_idle_revert()
    elif level == LEVEL_SHOWS:
        prev_artist = selected_artist
        level = LEVEL_ARTISTS
        selected_artist = None
        browse_enc.steps = ARTIST_NAMES.index(prev_artist) if prev_artist in ARTIST_NAMES else 0
        draw_list()
        arm_idle_revert()
    # LEVEL_ARTISTS: already at the top, no-op
    else:
        arm_idle_revert()


def show_overlay(line1, line2, revert_after=1.5, draw_fn=None):
    """draw_fn, if given, replaces the default line1/line2 text layout —
    used by the volume panel below without duplicating the revert-timer
    plumbing every overlay needs."""
    global overlay_timer, overlay_active
    overlay_active = True

    with display_lock:
        canvas = Image.new("RGB", (280, 240), BG)
        draw = ImageDraw.Draw(canvas)
        draw_frame_border(draw)
        if draw_fn is not None:
            draw_fn(draw)
        else:
            draw.text((PAD, 90), line1, font=font_np_giant, fill=GOLD)
            draw.text((PAD, 150), line2, font=font_meta, fill=DIM)
        disp.ShowImage(canvas.rotate(90, expand=True))

    if overlay_timer is not None:
        overlay_timer.cancel()

    def _revert():
        global overlay_active
        overlay_active = False
        if level == LEVEL_TRACKS:
            draw_tracks_view()
        else:
            draw_list()

    overlay_timer = threading.Timer(revert_after, _revert)
    overlay_timer.daemon = True
    overlay_timer.start()


VOLUME_FLOOR = 50  # below this the speaker is inaudible — don't let the knob spin for nothing

VOLUME_PANEL_GREY = (128, 128, 128)  # "50% grey" — a literal mid-grey badge
VOLUME_BAR_TRACK = (90, 90, 90)
VOLUME_BAR_FILL = GOLD


def draw_speaker_icon(draw, cx, cy, color, size=15):
    """Speaker body + cone + two sound-wave arcs, built from primitives —
    no icon font/asset needed for one glyph."""
    body_w, body_h = size * 0.55, size * 0.9
    left = cx - size * 1.3
    draw.rectangle(
        [left, cy - body_h / 2, left + body_w, cy + body_h / 2],
        fill=color,
    )
    draw.polygon([
        (left + body_w, cy - body_h / 2),
        (left + body_w + size * 0.7, cy - size),
        (left + body_w + size * 0.7, cy + size),
        (left + body_w, cy + body_h / 2),
    ], fill=color)
    tip_x = left + body_w + size * 0.7
    for r in (size * 0.55, size * 0.95):
        draw.arc(
            [tip_x - r * 0.2, cy - r, tip_x + r * 1.6, cy + r],
            start=-45, end=45, fill=color, width=2,
        )


def draw_volume_panel(draw, vol):
    panel_w, panel_h = 148, 116
    px0 = (280 - panel_w) // 2
    py0 = (240 - panel_h) // 2 - 6
    draw.rounded_rectangle(
        [(px0, py0), (px0 + panel_w, py0 + panel_h)],
        radius=16, fill=VOLUME_PANEL_GREY,
    )

    draw_speaker_icon(draw, px0 + panel_w // 2, py0 + 42, WHITE)

    bar_w = panel_w - 36
    bar_x0 = px0 + 18
    bar_y0 = py0 + panel_h - 30
    bar_h = 10
    draw.rounded_rectangle(
        [(bar_x0, bar_y0), (bar_x0 + bar_w, bar_y0 + bar_h)],
        radius=bar_h // 2, fill=VOLUME_BAR_TRACK,
    )
    fill_w = max(bar_h, round(bar_w * (vol / 100)))
    draw.rounded_rectangle(
        [(bar_x0, bar_y0), (bar_x0 + fill_w, bar_y0 + bar_h)],
        radius=bar_h // 2, fill=VOLUME_BAR_FILL,
    )


def set_volume(new_volume):
    global volume
    volume = max(VOLUME_FLOOR, min(100, new_volume))
    subprocess.run(["amixer", "sset", "Speaker", f"{volume}%"], capture_output=True)
    print(f"Volume: {volume}%")
    show_overlay(None, None, draw_fn=lambda draw: draw_volume_panel(draw, volume))


def volume_up():
    set_volume(volume + 5)


def volume_down():
    set_volume(volume - 5)


def toggle_mute():
    """Real implementation, but only reachable via the remote control API
    below — the physical Volume encoder's click still isn't wired to this
    (see on_vol_button_pressed): that encoder has no VCC connected, which
    makes its click too noisy/unreliable to trust for something this
    disruptive. Remote HTTP calls don't go through that noisy button at all,
    so muting from the mirror page is safe even though the physical button
    isn't re-wired yet."""
    global muted, pre_mute_volume, volume
    muted = not muted
    if muted:
        pre_mute_volume = volume
        volume = 0
    else:
        volume = pre_mute_volume
    subprocess.run(["amixer", "sset", "Speaker", f"{volume}%"], capture_output=True)
    label = "Muted" if muted else "Unmuted"
    print(label)
    show_overlay(label, "")


def on_vol_button_pressed():
    print("Mute disabled for now — Volume encoder VCC isn't wired yet (unreliable without it).")


# Remote control, for the mirror viewer page — same trust-the-LAN, no-auth
# posture as station_browser.py's control server. Runs in-process since it
# needs direct access to the live browse/playback state.
CONTROL_PORT = 8001


def remote_next():
    browse_enc.steps += 1
    on_rotate()


def remote_prev():
    browse_enc.steps -= 1
    on_rotate()


def remote_select():
    """Equivalent of pressing the Browse button — drills into an artist,
    starts playing a show, or (in Tracks) does nothing, same as physical."""
    on_browse_pressed()


def remote_back():
    """Equivalent of pressing the dedicated Back button — backs out a
    level (Tracks -> Shows -> Artists)."""
    on_back_pressed()


def current_label():
    """What's currently highlighted, for levels remote_select would act on
    — Tracks already has its own now_playing/track fields below."""
    items = current_list()
    if not items or level == LEVEL_TRACKS:
        return None
    item = items[current_index()]
    if level == LEVEL_ARTISTS:
        return item
    return item.get("date", "") or item.get("title", "")


def control_state():
    now_playing = None
    if level == LEVEL_TRACKS and selected_show is not None:
        artist = selected_show.get("creator") or "Unknown Artist"
        if isinstance(artist, list):
            artist = artist[0]
        now_playing = artist
    return {
        "level": {LEVEL_ARTISTS: "artists", LEVEL_SHOWS: "shows", LEVEL_TRACKS: "tracks"}[level],
        "highlighted": current_label(),
        "now_playing": now_playing,
        "track": f"{current_track_index + 1} of {len(current_tracks)}" if current_tracks else None,
        "volume": volume,
        "muted": muted,
    }


class ControlHandler(http.server.BaseHTTPRequestHandler):
    ACTIONS = {
        "/next": remote_next,
        "/prev": remote_prev,
        "/select": remote_select,
        "/back": remote_back,
        "/volume_up": volume_up,
        "/volume_down": volume_down,
        "/mute": toggle_mute,
    }

    def _send_json(self, code, payload):
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/state":
            self._send_json(200, control_state())
        else:
            self._send_json(404, {"error": "not found"})

    def do_POST(self):
        action = self.ACTIONS.get(self.path)
        if action is None:
            self._send_json(404, {"error": "not found"})
            return
        action()
        self._send_json(200, control_state())

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "*")
        self.end_headers()

    def log_message(self, format, *args):
        pass  # keep console output focused on playback status, not HTTP access noise


def start_control_server():
    server = http.server.ThreadingHTTPServer(("0.0.0.0", CONTROL_PORT), ControlHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()


browse_enc.when_rotated = on_rotate
browse_btn.when_pressed = on_browse_pressed
back_btn.when_pressed = on_back_pressed
vol_enc.when_rotated_clockwise = volume_up
vol_enc.when_rotated_counter_clockwise = volume_down
vol_btn.when_pressed = on_vol_button_pressed

start_control_server()
set_volume(volume)

draw_list()
print("Turn to browse, press to select/play. Back button (GPIO17) backs out a level. "
      "In a show, turning Browse skips tracks directly. Ctrl+C to quit.")

try:
    pause()
except KeyboardInterrupt:
    pass
finally:
    stop_playback()
    disp.module_exit()
