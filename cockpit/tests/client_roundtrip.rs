//! Test de bout en bout du client HTTP : un vrai serveur local éphémère,
//! une vraie connexion, une vraie réponse. Pas de mock de socket.
//!
//! Ce que ce test couvre et que les tests unitaires ne peuvent pas couvrir :
//! la requête émise est bien celle attendue, le port est bien celui demandé,
//! et un code non-200 remonte comme erreur plutôt que comme corps vide.

use std::io::{Read, Write};
use std::net::TcpListener;
use std::sync::mpsc;
use std::time::Duration;

use poker_cockpit::client::{ClientError, RuntimeClient};
use poker_cockpit::model::Snapshot;

/// Serveur à réponse unique : renvoie `response` au premier client, capture la
/// requête reçue, puis s'arrête.
fn one_shot_server(response: Vec<u8>) -> (u16, mpsc::Receiver<String>) {
    let listener = TcpListener::bind("127.0.0.1:0").expect("port éphémère");
    let port = listener.local_addr().expect("adresse locale").port();
    let (sender, receiver) = mpsc::channel();

    std::thread::spawn(move || {
        if let Ok((mut stream, _)) = listener.accept() {
            let mut buffer = [0u8; 2048];
            let read = stream.read(&mut buffer).unwrap_or(0);
            let request = String::from_utf8_lossy(&buffer[..read]).to_string();
            let _ = sender.send(request);
            let _ = stream.write_all(&response);
            let _ = stream.flush();
        }
    });

    (port, receiver)
}

fn ok_response(body: &str) -> Vec<u8> {
    format!(
        "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {}\r\n\r\n{}",
        body.len(),
        body
    )
    .into_bytes()
}

#[test]
fn fetches_and_parses_a_snapshot_from_a_local_server() {
    let snapshot_json = include_str!("fixtures/snapshot_nominal.json");
    let (port, request_rx) = one_shot_server(ok_response(snapshot_json));

    let client = RuntimeClient::new("127.0.0.1", port, Duration::from_secs(2))
        .expect("client local accepté");
    let body = client.snapshot().expect("snapshot récupéré");

    let request = request_rx
        .recv_timeout(Duration::from_secs(2))
        .expect("requête reçue");
    assert!(
        request.starts_with("GET /runtime-snapshot HTTP/1.1"),
        "{request}"
    );
    assert!(request.contains("Connection: close"), "{request}");

    let snapshot = Snapshot::parse(&body).expect("corps JSON valide");
    assert!(snapshot.is_running);
    assert_eq!(snapshot.decision.action.as_deref(), Some("RAISE"));
}

#[test]
fn a_non_200_status_is_an_error_not_an_empty_body() {
    let response = b"HTTP/1.1 503 Service Unavailable\r\nContent-Length: 0\r\n\r\n".to_vec();
    let (port, _rx) = one_shot_server(response);

    let client = RuntimeClient::new("127.0.0.1", port, Duration::from_secs(2))
        .expect("client local accepté");

    match client.snapshot() {
        Err(ClientError::Status(503)) => {}
        other => panic!("attendu: statut 503, obtenu: {other:?}"),
    }
}

#[test]
fn a_closed_port_reports_a_connection_error() {
    // Un port éphémère fermé : on l'obtient en liant puis en relâchant.
    let listener = TcpListener::bind("127.0.0.1:0").expect("port éphémère");
    let port = listener.local_addr().expect("adresse").port();
    drop(listener);

    let client = RuntimeClient::new("127.0.0.1", port, Duration::from_millis(300))
        .expect("client local accepté");

    match client.snapshot() {
        Err(ClientError::Connect(_)) | Err(ClientError::Io(_)) => {}
        other => panic!("attendu: erreur de connexion, obtenu: {other:?}"),
    }
}

#[test]
fn a_chunked_snapshot_is_accepted() {
    let snapshot_json = include_str!("fixtures/snapshot_nominal.json");
    let half = snapshot_json.len() / 2;
    let (first, second) = snapshot_json.split_at(half);
    let mut response = Vec::new();
    response.extend_from_slice(
        b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nTransfer-Encoding: chunked\r\n\r\n",
    );
    for chunk in [first, second] {
        response.extend_from_slice(format!("{:x}\r\n", chunk.len()).as_bytes());
        response.extend_from_slice(chunk.as_bytes());
        response.extend_from_slice(b"\r\n");
    }
    response.extend_from_slice(b"0\r\n\r\n");

    let (port, _rx) = one_shot_server(response);
    let client = RuntimeClient::new("127.0.0.1", port, Duration::from_secs(2))
        .expect("client local accepté");

    let body = client.snapshot().expect("chunked accepté");
    let snapshot = Snapshot::parse(&body).expect("corps reconstitué");
    assert_eq!(snapshot.tracker.street.as_deref(), Some("FLOP"));
}
