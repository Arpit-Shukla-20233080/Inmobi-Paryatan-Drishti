import {createContext,useContext} from "react";
export const ReviewContext=createContext(null);
export function useReview(){return useContext(ReviewContext);}
