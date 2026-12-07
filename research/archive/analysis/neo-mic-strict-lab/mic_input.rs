//! Synthetic research option: validate one hypothesized microphone report shape.

#[cfg(any(feature = "research-strict-mic", test))]
fn input_crc(body: &[u8]) -> u32 {
    let mut crc = !0u32;
    for b in std::iter::once(&0xa1u8).chain(body.iter()) {
        crc ^= u32::from(*b);
        for _ in 0..8 {
            crc = (crc >> 1) ^ (0xedb88320u32 & (0u32.wrapping_sub(crc & 1)));
        }
    }
    !crc
}

fn payload(report: &[u8]) -> Option<&[u8]> {
    #[cfg(feature = "research-strict-mic")]
    {
        if report.len() != 78 || report[0] != 0x31 || report[1] & 0x0f != 2 {
            return None;
        }
        let actual = u32::from_le_bytes(report[74..78].try_into().ok()?);
        if input_crc(&report[..74]) != actual { return None; }
        Some(&report[3..74])
    }
    #[cfg(not(feature = "research-strict-mic"))]
    {
        // Callers already classify reports; retain their previous n > 3 slice.
        report.get(3..).filter(|p| !p.is_empty())
    }
}

pub(crate) fn decode_report(dec: &mut opus::Decoder, report: &[u8], pcm: &mut [i16]) -> Option<usize> {
    let encoded=payload(report)?;
    #[cfg(feature = "research-strict-mic")]
    if dec.get_nb_samples(encoded).ok()? != 480 { return None; }
    dec.decode(encoded, pcm, false).ok()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn report(frame: u8, bytes: &[u8; 71]) -> [u8; 78] {
        let mut r = [0;78]; r[0]=0x31; r[1]=2; r[2]=frame;
        r[3..74].copy_from_slice(bytes);
        // Independently cross-checked zlib known vector below.
        { let c=input_crc(&r[..74]); r[74..].copy_from_slice(&c.to_le_bytes()); }
        r
    }

    #[cfg(feature="research-strict-mic")]
    #[test]
    fn crc_known_vector_and_unrecognized_shapes() {
        let mut data = [0;71];
        for (i, v) in data.iter_mut().enumerate() { *v=i as u8; }
        let r=report(0x42,&data);
        assert_eq!(input_crc(&r[..74]),0x0c1acc0d); // zlib(a1 31 02 42 00..46)
        assert_eq!(payload(&r).unwrap(),&data);
        let mut bad=r; bad[4]^=1; assert!(payload(&bad).is_none());
        bad=r; bad[74]^=1; assert!(payload(&bad).is_none());
        bad=r; bad[0]=0x32; assert!(payload(&bad).is_none());
        for kind in 0..16 {
            if kind == 2 { continue; }
            bad=r; bad[1]=kind; let c=input_crc(&bad[..74]); bad[74..].copy_from_slice(&c.to_le_bytes());
            assert!(payload(&bad).is_none());
        }
        for n in 0..78 { assert!(payload(&r[..n]).is_none()); }
        let mut extra=r.to_vec(); extra.push(0); assert!(payload(&extra).is_none());
        let mut high=r; high[1]=0xa2; let c=input_crc(&high[..74]); high[74..].copy_from_slice(&c.to_le_bytes());
        assert_eq!(payload(&high).unwrap(),&data);
    }

    #[cfg(feature="research-strict-mic")]
    #[test]
    fn rejected_report_never_enters_decoder() {
        let mut enc=opus::Encoder::new(48000,opus::Channels::Mono,opus::Application::Audio).unwrap();
        enc.set_vbr(false).unwrap(); enc.set_bitrate(opus::Bitrate::Bits(56800)).unwrap();
        let mut bytes=[0;71]; assert_eq!(enc.encode(&[300i16;480],&mut bytes).unwrap(),71);
        let good=report(7,&bytes); let mut bad=good; bad[74]^=1;
        let mut a=opus::Decoder::new(48000,opus::Channels::Mono).unwrap();
        let mut b=opus::Decoder::new(48000,opus::Channels::Mono).unwrap();
        let mut first=[0i16;480]; let mut second=[0i16;480];
        assert!(decode_report(&mut a,&bad,&mut first).is_none());
        assert_eq!(decode_report(&mut a,&good,&mut first),Some(480));
        assert_eq!(decode_report(&mut b,&good,&mut second),Some(480));
        assert_eq!(first,second);
    }

    #[cfg(feature="research-strict-mic")]
    #[test]
    fn rejects_valid_twenty_ms_packet_without_decoding() {
        let mut enc=opus::Encoder::new(48000,opus::Channels::Mono,opus::Application::Audio).unwrap();
        enc.set_vbr(false).unwrap(); enc.set_bitrate(opus::Bitrate::Bits(28400)).unwrap();
        let mut bytes=[0;71]; assert_eq!(enc.encode(&[300i16;960],&mut bytes).unwrap(),71);
        let good_crc=report(7,&bytes);
        let mut dec=opus::Decoder::new(48000,opus::Channels::Mono).unwrap();
        assert_eq!(dec.get_nb_samples(&bytes).unwrap(),960);
        assert!(payload(&good_crc).is_some());
        assert!(decode_report(&mut dec,&good_crc,&mut [0i16;960]).is_none());
    }

    #[test]
    fn actual_decode_helper_compares_with_generated_reference() {
        let mut enc=opus::Encoder::new(48000,opus::Channels::Mono,opus::Application::Audio).unwrap();
        enc.set_vbr(false).unwrap(); enc.set_bitrate(opus::Bitrate::Bits(56800)).unwrap();
        let mut dec=opus::Decoder::new(48000,opus::Channels::Mono).unwrap();
        let mut reference=opus::Decoder::new(48000,opus::Channels::Mono).unwrap();
        let mut differing=0;
        for frame in 0..100 {
            let mut input=[0i16;480];
            for (i, v) in input.iter_mut().enumerate() {
                *v=(12000.0*((frame*480+i) as f64*2.0*std::f64::consts::PI*880.0/48000.0).sin()).round() as i16;
            }
            let mut encoded=[0u8;71]; assert_eq!(enc.encode(&input,&mut encoded).unwrap(),71);
            let r=report(frame as u8,&encoded); let mut out=[0i16;480]; let mut expected=[0i16;480];
            assert_eq!(decode_report(&mut dec,&r,&mut out),Some(480));
            assert_eq!(reference.decode(&encoded,&mut expected,false).unwrap(),480);
            differing+=out.iter().zip(expected).filter(|(a,b)| **a != *b).count();
        }
        #[cfg(feature="research-strict-mic")]
        assert_eq!(differing,0);
        #[cfg(not(feature="research-strict-mic"))]
        assert!(differing>0);
        eprintln!("decoded_reference_differing_samples={differing}");
    }
}
