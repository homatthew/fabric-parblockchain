'use strict';

const fs = require('fs');
const { WorkloadModuleBase } = require('@hyperledger/caliper-core');

const OPERATIONS = ['transact_savings', 'deposit_checking', 'send_payment', 'write_check', 'amalgamate', 'query'];

class SmallBank extends WorkloadModuleBase {
    async initializeWorkloadModule(...args) {
        await super.initializeWorkloadModule(...args);
        const { accounts, zipf } = this.roundArguments;
        this.targeted = { submitted: 0, valid: 0 };
        let total = 0;
        this.cumulative = Array.from({ length: accounts }, (_, rank) => (total += 1 / Math.pow(rank + 1, zipf)));
        this.total = total;
    }

    account() {
        const target = Math.random() * this.total;
        let low = 0;
        let high = this.cumulative.length - 1;
        while (low < high) {
            const middle = (low + high) >> 1;
            if (this.cumulative[middle] < target) {
                low = middle + 1;
            } else {
                high = middle;
            }
        }
        return low;
    }

    async submitTransaction() {
        const first = this.account();
        let second = this.account();
        while (second === first) {
            second = this.account();
        }
        const targeted = Math.min(first, second) < this.roundArguments.targetedAccounts;
        this.targeted.submitted += targeted;
        const result = await this.sutAdapter.sendRequests({
            contractId: 'smallbank',
            contractFunction: OPERATIONS[Math.floor(Math.random() * OPERATIONS.length)],
            contractArguments: [String(first), String(second)],
            readOnly: false,
        });
        this.targeted.valid += targeted && result.IsCommitted();
    }

    async cleanupWorkloadModule() {
        fs.writeFileSync(`.work/targeted-${this.workerIndex}.json`, JSON.stringify(this.targeted));
    }
}

module.exports.createWorkloadModule = () => new SmallBank();
