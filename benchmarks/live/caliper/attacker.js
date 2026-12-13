'use strict';

const crypto = require('crypto');
const fs = require('fs');
const path = require('path');
const { Timestamp } = require('google-protobuf/google/protobuf/timestamp_pb');
const grpc = require('@grpc/grpc-js');
const { connect, signers } = require('@hyperledger/fabric-gateway');
const { common, gateway: gatewayProtos, ledger, msp, peer } = require('@hyperledger/fabric-protos');

const [mode, rateArgument, accountsArgument] = process.argv.slice(2);
const rate = Number(rateArgument);
const accounts = Number(accountsArgument);
const org1 = path.resolve(__dirname, '../.work/fabric-samples/test-network/organizations/peerOrganizations/org1.example.com');
const admin = path.join(org1, 'users/Admin@org1.example.com/msp');
const certificate = fs.readFileSync(path.join(admin, 'signcerts/Admin@org1.example.com-cert.pem'));
const sign = signers.newPrivateKeySigner(crypto.createPrivateKey(fs.readFileSync(path.join(admin, 'keystore/priv_sk'))));
const client = new grpc.Client('localhost:7051', grpc.credentials.createSsl(fs.readFileSync(path.join(org1, 'peers/peer0.org1.example.com/tls/ca.crt'))), {
    'grpc.ssl_target_name_override': 'peer0.org1.example.com',
    'grpc.default_authority': 'peer0.org1.example.com',
});
const contract = connect({ client, identity: { mspId: 'Org1MSP', credentials: certificate }, signer: sign }).getNetwork('mychannel').getContract('smallbank');
const sha256 = (...parts) => parts.reduce((hash, part) => hash.update(part), crypto.createHash('sha256')).digest();
const build = (Message, fields) => Object.entries(fields).reduce((message, [name, value]) => {
    message[`set${name}`](value);
    return message;
}, new Message());

const creator = build(msp.SerializedIdentity, { Mspid: 'Org1MSP', IdBytes: certificate }).serializeBinary();
const smallbank = () => build(peer.ChaincodeID, { Name: 'smallbank', Version: '1.0' });

function claimedResults(account) {
    const keys = [`c${account}`, `s${account}`];
    const keyWrites = build(ledger.rwset.kvrwset.KVRWSet, {
        ReadsList: keys.map((Key) => build(ledger.rwset.kvrwset.KVRead, { Key })),
        WritesList: keys.map((Key) => build(ledger.rwset.kvrwset.KVWrite, { Key, Value: Buffer.from('0') })),
    });
    const namespace = build(ledger.rwset.NsReadWriteSet, { Namespace: 'smallbank', Rwset: keyWrites.serializeBinary() });
    return build(ledger.rwset.TxReadWriteSet, { NsRwsetList: [namespace] }).serializeBinary();
}

async function submitFake(sequence) {
    const results = claimedResults(sequence % accounts);
    const nonce = crypto.randomBytes(24);
    const transactionId = sha256(nonce, creator).toString('hex');
    const extension = build(peer.ChaincodeHeaderExtension, { ChaincodeId: smallbank() });
    const seconds = Math.floor(Date.now() / 1000);
    const channelHeader = build(common.ChannelHeader, { Type: common.HeaderType.ENDORSER_TRANSACTION, ChannelId: 'mychannel', TxId: transactionId, Extension$: extension.serializeBinary() });
    channelHeader.setTimestamp(build(Timestamp, { Seconds: seconds }));
    const signatureHeader = build(common.SignatureHeader, { Creator: creator, Nonce: nonce }).serializeBinary();
    const action = build(peer.ChaincodeAction, { Results: results, ChaincodeId: smallbank(), Response: build(peer.Response, { Status: 200 }) });
    const response = build(peer.ProposalResponsePayload, { ProposalHash: sha256(nonce), Extension$: action.serializeBinary() });
    const payload = build(peer.ChaincodeActionPayload, { Action: build(peer.ChaincodeEndorsedAction, { ProposalResponsePayload: response.serializeBinary() }) });
    const transaction = build(peer.Transaction, { ActionsList: [build(peer.TransactionAction, { Header: signatureHeader, Payload: payload.serializeBinary() })] });
    const signed = build(common.Payload, {
        Header: build(common.Header, { ChannelHeader: channelHeader.serializeBinary(), SignatureHeader: signatureHeader }),
        Data: transaction.serializeBinary(),
    }).serializeBinary();
    const envelope = build(common.Envelope, { Payload: signed, Signature: await sign(sha256(signed)) });
    const request = build(gatewayProtos.SubmitRequest, { TransactionId: transactionId, ChannelId: 'mychannel', PreparedTransaction: envelope });
    await new Promise((resolve, reject) => client.makeUnaryRequest(
        '/gateway.Gateway/Submit', (message) => Buffer.from(message.serializeBinary()), (bytes) => bytes, request,
        (error) => (error ? reject(error) : resolve()),
    ));
}

async function endorseOnly(sequence) {
    const first = (2 * sequence) % accounts;
    await contract.newProposal('amalgamate', { arguments: [String(first), String(first + 1)] }).endorse();
}

const counts = { accepted: 0, refused: 0 };
const errors = new Set();
let sequence = 0;
setInterval(() => {
    const attempt = mode === 'fake' ? submitFake(sequence++) : endorseOnly(sequence++);
    attempt.then(() => counts.accepted++, (error) => {
        counts.refused++;
        errors.add(error.details || error.message);
    });
}, 1000 / rate);
process.on('SIGTERM', () => {
    console.log(JSON.stringify({ ...counts, errors: [...errors].slice(0, 3) }));
    process.exit(0);
});
