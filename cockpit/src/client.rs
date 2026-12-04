//! Client HTTP minimal, sans dépendance, pour l'API locale du runtime.
//!
//! Le cockpit ne parle qu'à `127.0.0.1` : une requête `GET`, un corps JSON.
//! Plutôt que d'embarquer une pile TLS/HTTP complète pour un aller-retour
//! localhost, ce module implémente exactement ce qui est nécessaire — et
//! refuse tout ce qui n'est pas demandé :
//!
//! - se connecte uniquement à une adresse **loopback** (pas d'URL arbitraire) ;
//! - délai de lecture borné, pour qu'un runtime gelé ne bloque jamais l'UI ;
//! - gère `Content-Length` **et** `Transfer-Encoding: chunked` ;
//! - toute réponse non-200 est une erreur explicite, jamais un corps vide
//!   présenté comme valide.

use std::io::{Read, Write};
use std::net::{IpAddr, SocketAddr, TcpStream, ToSocketAddrs};
use std::time::Duration;

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum ClientError {
    NonLoopback(String),
    Connect(String),
    Io(String),
    Status(u16),
    Malformed(String),
}

impl std::fmt::Display for ClientError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            ClientError::NonLoopback(host) => write!(f, "hôte non local refusé : {host}"),
            ClientError::Connect(err) => write!(f, "connexion impossible : {err}"),
            ClientError::Io(err) => write!(f, "lecture impossible : {err}"),
            ClientError::Status(code) => write!(f, "réponse HTTP {code}"),
            ClientError::Malformed(detail) => write!(f, "réponse illisible : {detail}"),
        }
    }
}

/// Vérifie qu'un hôte est bien la machine locale.
///
/// Un cockpit qui accepterait une adresse distante enverrait l'état du
/// portefeuille hors de la machine : le refus est ici, pas dans la config.
pub fn is_loopback(host: &str) -> bool {
    match host.trim().to_ascii_lowercase().as_str() {
        "localhost" | "127.0.0.1" | "::1" => true,
        other => other
            .parse::<IpAddr>()
            .map(|ip| ip.is_loopback())
            .unwrap_or(false),
    }
}

/// Décode une réponse HTTP brute en `(code, corps)`.
///
/// Fonction pure : c'est la partie la plus facile à casser (en-têtes,
/// découpage chunked, corps vide) et donc celle qu'on teste sans réseau.
pub fn parse_http_response(raw: &[u8]) -> Result<(u16, String), ClientError> {
    let header_end = raw
        .windows(4)
        .position(|window| window == b"\r\n\r\n")
        .ok_or_else(|| ClientError::Malformed("en-têtes incomplets".into()))?;

    let head = std::str::from_utf8(&raw[..header_end])
        .map_err(|_| ClientError::Malformed("en-têtes non UTF-8".into()))?;
    let mut lines = head.split("\r\n");
    let status_line = lines
        .next()
        .ok_or_else(|| ClientError::Malformed("ligne de statut absente".into()))?;
    let code: u16 = status_line
        .split_whitespace()
        .nth(1)
        .and_then(|value| value.parse().ok())
        .ok_or_else(|| ClientError::Malformed(format!("statut illisible : {status_line}")))?;

    let mut content_length: Option<usize> = None;
    let mut chunked = false;
    for line in lines {
        let Some((name, value)) = line.split_once(':') else {
            continue;
        };
        let name = name.trim().to_ascii_lowercase();
        let value = value.trim();
        match name.as_str() {
            "content-length" => content_length = value.parse().ok(),
            "transfer-encoding" if value.to_ascii_lowercase().contains("chunked") => chunked = true,
            _ => {}
        }
    }

    let body_bytes = &raw[header_end + 4..];
    let body = if chunked {
        dechunk(body_bytes)?
    } else if let Some(length) = content_length {
        if body_bytes.len() < length {
            return Err(ClientError::Malformed(format!(
                "corps tronqué : {} octets reçus, {length} annoncés",
                body_bytes.len()
            )));
        }
        body_bytes[..length].to_vec()
    } else {
        body_bytes.to_vec()
    };

    let body =
        String::from_utf8(body).map_err(|_| ClientError::Malformed("corps non UTF-8".into()))?;
    Ok((code, body))
}

/// Décode un corps `Transfer-Encoding: chunked`.
fn dechunk(raw: &[u8]) -> Result<Vec<u8>, ClientError> {
    let mut out = Vec::new();
    let mut rest = raw;
    loop {
        let line_end = rest
            .windows(2)
            .position(|window| window == b"\r\n")
            .ok_or_else(|| ClientError::Malformed("bloc chunked sans fin de ligne".into()))?;
        let size_text = std::str::from_utf8(&rest[..line_end])
            .map_err(|_| ClientError::Malformed("taille de bloc illisible".into()))?;
        // Un chunk peut porter une extension après ';'.
        let size_text = size_text.split(';').next().unwrap_or("").trim();
        let size = usize::from_str_radix(size_text, 16).map_err(|_| {
            ClientError::Malformed(format!("taille de bloc invalide : {size_text}"))
        })?;
        rest = &rest[line_end + 2..];
        if size == 0 {
            return Ok(out);
        }
        if rest.len() < size {
            return Err(ClientError::Malformed("bloc chunked tronqué".into()));
        }
        out.extend_from_slice(&rest[..size]);
        rest = &rest[size..];
        if rest.starts_with(b"\r\n") {
            rest = &rest[2..];
        }
    }
}

/// Client borné à une adresse loopback.
#[derive(Debug, Clone)]
pub struct RuntimeClient {
    addr: SocketAddr,
    timeout: Duration,
}

impl RuntimeClient {
    pub fn new(host: &str, port: u16, timeout: Duration) -> Result<Self, ClientError> {
        if !is_loopback(host) {
            return Err(ClientError::NonLoopback(host.to_string()));
        }
        let addr = (host, port)
            .to_socket_addrs()
            .map_err(|err| ClientError::Connect(err.to_string()))?
            .next()
            .ok_or_else(|| ClientError::Connect("adresse non résolue".into()))?;
        Ok(Self { addr, timeout })
    }

    pub fn fetch(&self, path: &str) -> Result<String, ClientError> {
        let mut stream = TcpStream::connect_timeout(&self.addr, self.timeout)
            .map_err(|err| ClientError::Connect(err.to_string()))?;
        stream
            .set_read_timeout(Some(self.timeout))
            .map_err(|err| ClientError::Io(err.to_string()))?;
        stream
            .set_write_timeout(Some(self.timeout))
            .map_err(|err| ClientError::Io(err.to_string()))?;

        let host_header = match self.addr.ip() {
            IpAddr::V4(ip) => format!("{ip}:{}", self.addr.port()),
            IpAddr::V6(ip) => format!("[{ip}]:{}", self.addr.port()),
        };
        let request = format!(
            "GET {path} HTTP/1.1\r\nHost: {host_header}\r\nAccept: application/json\r\nConnection: close\r\n\r\n"
        );
        stream
            .write_all(request.as_bytes())
            .map_err(|err| ClientError::Io(err.to_string()))?;

        let mut raw = Vec::new();
        stream
            .read_to_end(&mut raw)
            .map_err(|err| ClientError::Io(err.to_string()))?;

        let (code, body) = parse_http_response(&raw)?;
        if code != 200 {
            return Err(ClientError::Status(code));
        }
        Ok(body)
    }

    pub fn snapshot(&self) -> Result<String, ClientError> {
        self.fetch("/runtime-snapshot")
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn accepts_only_loopback_hosts() {
        assert!(is_loopback("127.0.0.1"));
        assert!(is_loopback("localhost"));
        assert!(is_loopback("::1"));
        assert!(is_loopback("127.0.0.2"));
        assert!(!is_loopback("192.168.1.10"));
        assert!(!is_loopback("example.com"));
        assert!(!is_loopback("8.8.8.8"));
    }

    #[test]
    fn client_refuses_a_remote_host() {
        let err = RuntimeClient::new("example.com", 8005, Duration::from_secs(1)).unwrap_err();
        assert!(matches!(err, ClientError::NonLoopback(_)));
    }

    #[test]
    fn parses_content_length_body() {
        let raw = b"HTTP/1.1 200 OK\r\nContent-Length: 11\r\nContent-Type: application/json\r\n\r\n{\"a\": true}";
        let (code, body) = parse_http_response(raw).expect("réponse valide");
        assert_eq!(code, 200);
        assert_eq!(body, "{\"a\": true}");
    }

    #[test]
    fn parses_chunked_body() {
        let raw = b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n5\r\nhello\r\n6\r\n world\r\n0\r\n\r\n";
        let (code, body) = parse_http_response(raw).expect("chunked valide");
        assert_eq!(code, 200);
        assert_eq!(body, "hello world");
    }

    #[test]
    fn ignores_chunk_extensions() {
        let raw = b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n5;name=value\r\nhello\r\n0\r\n\r\n";
        let (_, body) = parse_http_response(raw).expect("extension tolérée");
        assert_eq!(body, "hello");
    }

    #[test]
    fn detects_a_truncated_body() {
        let raw = b"HTTP/1.1 200 OK\r\nContent-Length: 50\r\n\r\n{}";
        match parse_http_response(raw) {
            Err(ClientError::Malformed(message)) => {
                assert!(message.contains("tronqué"), "{message}")
            }
            other => panic!("attendu: corps tronqué, obtenu: {other:?}"),
        }
    }

    #[test]
    fn rejects_headers_without_terminator() {
        let raw = b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n";
        assert!(matches!(
            parse_http_response(raw),
            Err(ClientError::Malformed(_))
        ));
    }

    #[test]
    fn surfaces_the_status_code() {
        let raw = b"HTTP/1.1 503 Service Unavailable\r\nContent-Length: 0\r\n\r\n";
        let (code, body) = parse_http_response(raw).expect("réponse lisible");
        assert_eq!(code, 503);
        assert!(body.is_empty());
    }
}
