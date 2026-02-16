import { createContext, useContext, useState, type ReactNode } from 'react';

interface ContextBridgeType {
    // Data transferred from Library/Chat into Analysis
    searchQuery: string;
    selectedDocuments: string[];
    searchChunks: any[];

    // Methods to update context
    sendToAnalysis: (query: string, docs: string[], chunks: any[]) => void;
    clearBridge: () => void;

    // State to track if data was imported
    hasBridgeData: boolean;
}

const ContextBridgeContext = createContext<ContextBridgeType | undefined>(undefined);

export function ContextBridgeProvider({ children }: { children: ReactNode }) {
    const [searchQuery, setSearchQuery] = useState('');
    const [selectedDocuments, setSelectedDocuments] = useState<string[]>([]);
    const [searchChunks, setSearchChunks] = useState<any[]>([]);
    const [hasBridgeData, setHasBridgeData] = useState(false);

    const sendToAnalysis = (query: string, docs: string[], chunks: any[]) => {
        setSearchQuery(query);
        setSelectedDocuments(docs);
        setSearchChunks(chunks);
        setHasBridgeData(true);
    };

    const clearBridge = () => {
        setSearchQuery('');
        setSelectedDocuments([]);
        setSearchChunks([]);
        setHasBridgeData(false);
    };

    return (
        <ContextBridgeContext.Provider
            value={{
                searchQuery,
                selectedDocuments,
                searchChunks,
                sendToAnalysis,
                clearBridge,
                hasBridgeData,
            }}
        >
            {children}
        </ContextBridgeContext.Provider>
    );
}

export function useContextBridge() {
    const context = useContext(ContextBridgeContext);
    if (context === undefined) {
        throw new Error('useContextBridge must be used within a ContextBridgeProvider');
    }
    return context;
}
